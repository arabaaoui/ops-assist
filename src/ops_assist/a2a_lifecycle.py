"""Offline, deterministic A2A task lifecycle demonstration."""

import asyncio
import json
from contextlib import asynccontextmanager
from uuid import uuid4

import httpx
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.request_handlers import DefaultRequestHandlerV2
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater
from a2a.types import (
    AgentCapabilities,
    AgentCard,
    AgentInterface,
    AgentSkill,
    Part,
    Task,
    TaskState,
    TaskStatus,
)
from a2a.utils.errors import TaskNotCancelableError
from google.protobuf.json_format import ParseDict
from google.protobuf.struct_pb2 import Value
from starlette.applications import Starlette

from .observability import ReplaySource
from .tools import make_tools


def build_card():
    """Describe the in-memory agent."""
    return AgentCard(
        name="lifecycle-demo",
        description="A scripted latency investigation.",
        version="1.0.0",
        supported_interfaces=[
            AgentInterface(url="http://test/", protocol_binding="JSONRPC", protocol_version="1.0")
        ],
        capabilities=AgentCapabilities(streaming=True),
        default_input_modes=["text/plain"],
        default_output_modes=["text/plain", "application/json"],
        skills=[
            AgentSkill(
                id="investigate-latency",
                name="Investigate latency",
                description="Inspect replayed alerts.",
                tags=["latency"],
            )
        ],
    )


class LifecycleExecutor(AgentExecutor):
    """Produce a fixed sequence of events using read-only replay tools."""

    def __init__(self):
        """Bind only the replay alert reader."""
        self.tools = {
            tool.__name__: tool
            for tool in make_tools(ReplaySource("payment-latency"))
            if tool.__name__ == "get_alerts"
        }

    async def execute(self, context: RequestContext, event_queue):
        """Execute or resume the scripted investigation."""
        updater = TaskUpdater(event_queue, context.task_id, context.context_id)
        if context.current_task is None:
            await event_queue.enqueue_event(
                Task(
                    id=context.task_id,
                    context_id=context.context_id,
                    status=TaskStatus(state=TaskState.TASK_STATE_SUBMITTED),
                    history=[context.message],
                )
            )
        await updater.start_work(
            updater.new_agent_message([Part(text="Investigating payment latency.")])
        )
        question = context.get_user_input().strip().lower()
        if question == "slow investigation":
            await asyncio.Event().wait()
        elif question == "why is payment slow?":
            await updater.requires_input(
                updater.new_agent_message([Part(text="Which time window?")])
            )
        else:
            alerts = await self.tools["get_alerts"]()
            if alerts.get("status") != "ok":
                await updater.failed(
                    updater.new_agent_message([Part(text="Could not read alerts.")])
                )
                return
            await updater.add_artifact(
                name="report",
                parts=[
                    Part(text="Payment latency: recorded alerts."),
                    Part(data=ParseDict(alerts, Value())),
                ],
            )
            await updater.complete()

    async def cancel(self, context: RequestContext, event_queue):
        """Publish the cancellation event."""
        await TaskUpdater(event_queue, context.task_id, context.context_id).cancel()


class LifecycleHandler(DefaultRequestHandlerV2):
    """Return the existing task when a cancellation is repeated."""

    async def on_cancel_task(self, params, context):
        """Make repeated cancellation idempotent."""
        stored = await self._versioned_store.get(params.id, context)
        if stored and stored.task.status.state == TaskState.TASK_STATE_CANCELED:
            return stored.task
        try:
            return await super().on_cancel_task(params, context)
        except TaskNotCancelableError:
            stored = await self._versioned_store.get(params.id, context)
            if stored and stored.task.status.state == TaskState.TASK_STATE_CANCELED:
                return stored.task
            raise


def create_app():
    """Create an isolated application; the lifespan drains running tasks."""
    card = build_card()
    handler = LifecycleHandler(
        agent_executor=LifecycleExecutor(), task_store=InMemoryTaskStore(), agent_card=card
    )

    @asynccontextmanager
    async def lifespan(_app):
        yield
        await handler.aclose()

    return Starlette(
        routes=[*create_agent_card_routes(card), *create_jsonrpc_routes(handler, "/")],
        lifespan=lifespan,
    )


def message(text, *, task_id=None, context_id=None, references=None):
    """Build a protocol message for the scripted client."""
    result = {"messageId": str(uuid4()), "role": "ROLE_USER", "parts": [{"text": text}]}
    if task_id:
        result["taskId"] = task_id
    if context_id:
        result["contextId"] = context_id
    if references:
        result["referenceTaskIds"] = references
    return result


async def rpc(client, method, params):
    """Call a JSON-RPC method and return its envelope."""
    response = await client.post(
        "/",
        json={"jsonrpc": "2.0", "id": str(uuid4()), "method": method, "params": params},
        headers={"A2A-Version": "1.0"},
    )
    response.raise_for_status()
    return response.json()


async def stream(client, msg):
    """Collect the finite SSE stream and return its protocol events."""
    response = await client.post(
        "/",
        json={
            "jsonrpc": "2.0",
            "id": str(uuid4()),
            "method": "SendStreamingMessage",
            "params": {"message": msg},
        },
        headers={"A2A-Version": "1.0"},
    )
    response.raise_for_status()
    events = []
    for line in response.text.splitlines():
        if line.startswith("data:"):
            payload = json.loads(line[5:].strip())
            if "error" in payload:
                raise RuntimeError(str(payload["error"]))
            result = payload["result"]
            events.append(next(iter(result.values())))
    return events


def show(events):
    """Print each task state or artifact."""
    for event in events:
        if "artifact" in event:
            print(f"Artifact: {event['artifact']['name']}")
        elif "status" in event:
            status = event["status"]
            text = " ".join(
                part.get("text", "") for part in status.get("message", {}).get("parts", [])
            )
            print(f"State: {status['state']}" + (f" — {text}" if text else ""))


def check(condition, message):
    """Enforce a demonstration invariant even under optimization."""
    if not condition:
        raise RuntimeError(message)


async def demo():
    """Exercise the protocol using an in-memory ASGI client."""
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        first = await stream(client, message("Why is payment slow?"))
        show(first)
        task, context = first[0]["id"], first[0]["contextId"]
        check(
            first[-1]["status"]["state"] == "TASK_STATE_INPUT_REQUIRED",
            "lifecycle invariant failed",
        )
        resumed = await stream(client, message("last 30 minutes", task_id=task, context_id=context))
        show(resumed)
        check(
            resumed[-1]["status"]["state"] == "TASK_STATE_COMPLETED", "lifecycle invariant failed"
        )
        result = await rpc(client, "GetTask", {"id": task})
        check(
            result["result"]["status"]["state"] == "TASK_STATE_COMPLETED",
            "lifecycle invariant failed",
        )
        print("GetTask: TASK_STATE_COMPLETED")
        rejected = await rpc(client, "CancelTask", {"id": task})
        check(rejected["error"]["code"] == -32002, "lifecycle invariant failed")
        print("CancelTask completed: TaskNotCancelableError (-32002)")
        refined = await stream(
            client, message("Refine the report", context_id=context, references=[task])
        )
        show(refined)
        check(
            refined[0]["id"] != task and refined[0]["contextId"] == context,
            "lifecycle invariant failed",
        )
        print("Refinement: new task in the same context")
        # ASGITransport buffers SSE until the stream closes, so start this long task
        # non-blocking and cancel it with a second request.
        slow = await rpc(
            client,
            "SendMessage",
            {
                "message": message("slow investigation"),
                "configuration": {"returnImmediately": True},
            },
        )
        slow_task = slow["result"]["task"]
        slow_id = slow_task["id"]
        for _ in range(100):
            state = (await rpc(client, "GetTask", {"id": slow_id}))["result"]["status"]["state"]
            if state == "TASK_STATE_WORKING":
                break
            await asyncio.sleep(0)
        check(state == "TASK_STATE_WORKING", "lifecycle invariant failed")
        print("Slow investigation: " + state)
        canceled = await rpc(client, "CancelTask", {"id": slow_id})
        check(
            canceled["result"]["status"]["state"] == "TASK_STATE_CANCELED",
            "lifecycle invariant failed",
        )
        print("CancelTask: TASK_STATE_CANCELED")
        again = await rpc(client, "CancelTask", {"id": slow_id})
        check(
            again["result"]["status"]["state"] == "TASK_STATE_CANCELED",
            "lifecycle invariant failed",
        )
        print("CancelTask repeated: TASK_STATE_CANCELED")


def run_demo():
    """Run the offline scripted client."""
    asyncio.run(demo())
