import asyncio
import socket

import httpx

from ops_assist.a2a_lifecycle import LifecycleExecutor, create_app, message, rpc, stream


def test_lifecycle_offline(monkeypatch):
    def deny(*args, **kwargs):
        raise AssertionError("network forbidden")

    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setenv("OPS_ASSIST_SOURCE", "live")
    monkeypatch.setenv("OPS_ASSIST_ALLOW_WRITES", "1")

    async def run():
        app = create_app()
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client,
        ):
            card = (await client.get("/.well-known/agent-card.json")).json()
            assert card["capabilities"]["streaming"] is True
            assert card["skills"][0]["id"] == "investigate-latency"
            first = await asyncio.wait_for(stream(client, message("Why is payment slow?")), 3)
            assert [e["status"]["state"] for e in first] == [
                "TASK_STATE_SUBMITTED",
                "TASK_STATE_WORKING",
                "TASK_STATE_INPUT_REQUIRED",
            ]
            assert first[-1]["status"]["message"]["parts"][0]["text"] == "Which time window?"
            task_id, context_id = first[0]["id"], first[0]["contextId"]
            resumed = await stream(
                client, message("last 30 minutes", task_id=task_id, context_id=context_id)
            )
            assert resumed[0]["status"]["state"] == "TASK_STATE_WORKING"
            assert resumed[0]["taskId"] == task_id and resumed[0]["contextId"] == context_id
            assert resumed[1]["artifact"]["name"] == "report"
            assert resumed[1]["artifact"]["parts"][0]["text"]
            assert resumed[1]["artifact"]["parts"][1]["data"]["alerts"]
            assert resumed[2]["status"]["state"] == "TASK_STATE_COMPLETED"
            final = (await rpc(client, "GetTask", {"id": task_id}))["result"]
            assert final["status"]["state"] == "TASK_STATE_COMPLETED"
            assert final["artifacts"][0]["name"] == "report"
            assert (await rpc(client, "CancelTask", {"id": task_id}))["error"]["code"] == -32002
            attempted = await rpc(
                client,
                "SendMessage",
                {"message": message("again", task_id=task_id, context_id=context_id)},
            )
            assert attempted["error"]["code"] == -32004
            refinement = await stream(
                client, message("Refine", context_id=context_id, references=[task_id])
            )
            new = refinement[0]
            assert new["id"] != task_id and new["contextId"] == context_id
            assert new["history"][0]["referenceTaskIds"] == [task_id]
            assert (await rpc(client, "GetTask", {"id": task_id}))["result"] == final

    asyncio.run(run())


def test_cancel_and_repeat():
    async def run():
        app = create_app()
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client,
        ):
            started = await rpc(
                client,
                "SendMessage",
                {
                    "message": message("slow investigation"),
                    "configuration": {"returnImmediately": True},
                },
            )
            task_id = started["result"]["task"]["id"]
            for _ in range(100):
                state = (await rpc(client, "GetTask", {"id": task_id}))["result"]["status"]["state"]
                if state == "TASK_STATE_WORKING":
                    break
                await asyncio.sleep(0)
            assert state == "TASK_STATE_WORKING"
            for _ in range(2):
                result = await rpc(client, "CancelTask", {"id": task_id})
                assert result["result"]["status"]["state"] == "TASK_STATE_CANCELED"
            assert (await rpc(client, "GetTask", {"id": task_id}))["result"]["status"][
                "state"
            ] == "TASK_STATE_CANCELED"

    asyncio.run(run())


def test_only_read_tools_exposed():
    assert set(LifecycleExecutor().tools) == {"get_alerts"}


def test_failed_and_demo(monkeypatch, capsys):
    from ops_assist import a2a_lifecycle as lifecycle

    original = LifecycleExecutor.__init__

    def failing_init(self):
        original(self)

        async def fail():
            return {"status": "error"}

        self.tools["get_alerts"] = fail

    monkeypatch.setattr(LifecycleExecutor, "__init__", failing_init)

    async def run_failed():
        app = create_app()
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client,
        ):
            events = await stream(client, message("go"))
            assert events[-1]["status"]["state"] == "TASK_STATE_FAILED"
            assert not any("artifact" in event for event in events)

    asyncio.run(run_failed())
    monkeypatch.setattr(LifecycleExecutor, "__init__", original)
    asyncio.run(lifecycle.demo())
    assert capsys.readouterr().out.strip().endswith("CancelTask repeated: TASK_STATE_CANCELED")


def test_demo_bad_state_raises(monkeypatch):
    import pytest

    from ops_assist import a2a_lifecycle as lifecycle

    async def bad_stream(client, msg):
        return [{"id": "a", "contextId": "b", "status": {"state": "TASK_STATE_FAILED"}}]

    monkeypatch.setattr(lifecycle, "stream", bad_stream)
    with pytest.raises(RuntimeError):
        asyncio.run(lifecycle.demo())


def test_concurrent_cancel():
    async def run():
        app = create_app()
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client,
        ):
            started = await rpc(
                client,
                "SendMessage",
                {
                    "message": message("slow investigation"),
                    "configuration": {"returnImmediately": True},
                },
            )
            task_id = started["result"]["task"]["id"]
            for _ in range(100):
                if (await rpc(client, "GetTask", {"id": task_id}))["result"]["status"][
                    "state"
                ] == "TASK_STATE_WORKING":
                    break
                await asyncio.sleep(0)
            results = await asyncio.gather(
                *(rpc(client, "CancelTask", {"id": task_id}) for _ in range(2))
            )
            assert all(r["result"]["status"]["state"] == "TASK_STATE_CANCELED" for r in results)

    asyncio.run(run())


def test_cancel_race_recovers_only_canceled(monkeypatch):
    from types import SimpleNamespace

    import pytest
    from a2a.server.request_handlers import DefaultRequestHandlerV2
    from a2a.types import TaskState
    from a2a.utils.errors import TaskNotCancelableError

    from ops_assist.a2a_lifecycle import LifecycleHandler

    async def run():
        state = SimpleNamespace(
            task=SimpleNamespace(status=SimpleNamespace(state=TaskState.TASK_STATE_WORKING))
        )

        class Store:
            async def get(self, task_id, context):
                return state

        handler = object.__new__(LifecycleHandler)
        handler._versioned_store = Store()

        async def raced(self, params, context):
            state.task.status.state = TaskState.TASK_STATE_CANCELED
            raise TaskNotCancelableError

        monkeypatch.setattr(DefaultRequestHandlerV2, "on_cancel_task", raced)
        assert await handler.on_cancel_task(SimpleNamespace(id="a"), None) is state.task

        async def failed(self, params, context):
            raise TaskNotCancelableError

        state.task.status.state = TaskState.TASK_STATE_COMPLETED
        monkeypatch.setattr(DefaultRequestHandlerV2, "on_cancel_task", failed)
        with pytest.raises(TaskNotCancelableError):
            await handler.on_cancel_task(SimpleNamespace(id="a"), None)

    asyncio.run(run())
