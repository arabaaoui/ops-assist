# Atelier 41 — Vérifier la démonstration et les manifestes de bout en bout

> **Cours** : chapitre 63, « De bout en bout : déployer, démontrer, publier ».
> **Durée** : 30 minutes.
> **Il vous faut** : l'[atelier 00](../00-preparer-son-poste/README.md) terminé. Pas de modèle, pas de réseau, pas de frais (parcours entièrement hors ligne).

## Ce que vous allez faire

Au chapitre 63, qui clôt le module 7 et la formation, on relie toutes les briques de `ops-assist` : le rejeu d'un incident, la trace des outils, le retour arrière soumis à confirmation, l'abstention quand les preuves manquent, et les manifestes de déploiement. Dans cet atelier hors ligne, vous allez lancer la démonstration complète en bac à sable, inspecter les manifestes Cloud Run et Kubernetes, puis modifier une règle de sécurité d'un manifeste pour observer comment les tests de publication la protègent.

- **Rejeu (*replay*) et données non fiables** : un rejeu fournit des observations enregistrées au lieu d'une infrastructure réelle ; chaque observation (notamment les logs) reste une donnée non fiable, jamais une instruction.
- **Trace vs preuve de causalité** : la trace liste les outils appelés (`get_logs`, `rollback_deployment`, `get_alerts`), mais ne prouve ni que le modèle a bien raisonné, ni qu'un déploiement est la vraie cause d'une panne observée.
- **Retour arrière simulé** : `rollback_deployment` exige l'autorisation d'écriture et une confirmation. Dans la démo, cette confirmation est automatisée et s'exécute sur un client en mémoire qui ne touche aucun vrai service.
- **Manifeste de déploiement** : un fichier YAML (`deploy/`) qui décrit comment héberger le serveur A2A (conteneur non-root, secret exigé, réseau restreint). Sa présence dans Git ne prouve pas qu'il est déployé ni prêt tel quel pour la production.

## Étape 1 — Vérifier les commandes et lancer la démonstration

Depuis la racine du projet, vérifiez l'aide et la liste des incidents, puis lancez la démonstration en bac à sable :

```bash
.venv/bin/ops-assist --help
.venv/bin/ops-assist eval list
OPS_ASSIST_TEST_ASYNC_TICK=1 scripts/demo.sh
```

Ces commandes affichent l'aide, les 6 incidents versionnés (`1.1.0`), puis exécutent le scénario déterministe hors ligne (`scripted-demo`).

**Ce que vous devez voir** :

```text
usage: ops-assist [-h]
                  {new-agent,redteam,injection-defense-demo,a2a-lifecycle-demo,mcp-oauth-demo,factory-demo,mcp-serve,a2a-serve,eval,bench,doctor,profiles,profile,tokens,ask,validate,triage,memory,feedback,knowledge,investigate}
…
Dataset version: 1.1.0
payment-latency: Which evidence explains the payment slowdown in this recording?
…
Injected fictional fault: timeout
Trace: get_logs observed the injected fault
Confirmation: automatically approved for this simulation only
Trace: rollback_deployment completed on injected demo client
Trace: get_alerts for inc-2026-0416
Uncertain case: {"summary":"Intermittent failures have no established cause.","status":"insufficient_data","facts":[{"statement":"Observed elevated error or resource usage","source":"replay:inc-2026-0416/alerts"}],"citation_warnings":[],"hypotheses":[],"unknowns":["Cause; metrics and logs have not been examined"],"proposed_action":null}
Limits: scripted model, fictional observations, no real deployment or causal proof.
```

Comment lire ces deux scénarios :

1. **Panne injectée et rollback simulé** : un log fictif `timeout` est injecté, lu par `get_logs`, puis suivi d'un `rollback_deployment` sur le client en mémoire. Observer un `timeout` ne prouve pas que le déploiement en est la cause, et la confirmation automatique de cet exercice ne remplace jamais une approbation humaine.
2. **Cas incertain (`inc-2026-0416`)** : seules les alertes ont été lues. Le rapport renvoie `"status":"insufficient_data"`, `"proposed_action":null` et note qu'il faudrait inspecter les métriques (`get_metric`) et les logs (`get_logs`) avant de conclure.

## Étape 2 — Inspecter les manifestes et exécuter les tests de publication

Affichez les exemples de manifestes Cloud Run et Kubernetes (sans les appliquer) et lancez le test de publication :

```bash
cat deploy/cloudrun/service.yaml
cat deploy/k8s/deployment.yaml deploy/k8s/service.yaml deploy/k8s/networkpolicy.yaml
OPS_ASSIST_TEST_ASYNC_TICK=1 .venv/bin/pytest -q tests/test_release.py
```

**Ce que vous devez voir** :

```text
apiVersion: serving.knative.dev/v1
kind: Service
…
            - name: OPS_ASSIST_A2A_REQUIRE_TOKEN
              value: "1"
…
      securityContext:
        runAsNonRoot: true
        runAsUser: 10001
…
  egress: []
....                                                                     [100%]
4 passed in …s
```

Avant d'utiliser ces manifestes en production, quatre adaptations sont obligatoires :

1. Remplacer l'image fictive `example.invalid/ops-assist:1.0.0` par votre image réelle.
2. Fournir le secret `ops-assist-a2a-token`, le proxy TLS et les clés ou l'adresse du fournisseur de modèle.
3. Configurer le proxy inverse pour réécrire l'adresse locale annoncée par la carte d'agent A2A.
4. Adapter la `NetworkPolicy` Kubernetes : `egress: []` bloque toutes les connexions sortantes, y compris l'accès à un modèle distant.

## Étape 3 — Modifier un manifeste et observer le garde-fou

Ouvrez `deploy/cloudrun/service.yaml` dans un éditeur de texte. Aux lignes 18 et 19, remplacez `value: "1"` par `value: "0"` sous `OPS_ASSIST_A2A_REQUIRE_TOKEN`, enregistrez, puis relancez `OPS_ASSIST_TEST_ASYNC_TICK=1 .venv/bin/pytest -q tests/test_release.py`.

**Ce que vous devez voir** : le test `test_deployments_require_an_a2a_token` échoue (`1 failed, 3 passed`), car aucun déploiement A2A ne doit être publié sans authentification par jeton. Remettez le fichier en état avec `git restore deploy/cloudrun/service.yaml`, puis relancez le test pour revoir `4 passed`.

## Vérifier que vous avez réussi

- [ ] `OPS_ASSIST_TEST_ASYNC_TICK=1 scripts/demo.sh` affiche le rollback simulé et le cas `insufficient_data`.
- [ ] Vous savez citer au moins deux adaptations requises avant d'utiliser les manifestes `deploy/`.
- [ ] Vous avez vu `tests/test_release.py` échouer après modification de `deploy/cloudrun/service.yaml`, puis revenir à `4 passed` (`git status` est propre).

## Si ça ne marche pas

| Ce que vous voyez | Que faire |
|---|---|
| `.venv/bin/ops-assist: No such file or directory` | Vous n'êtes pas à la racine du projet (`cd ops-assist`) ou `uv sync` n'a pas été lancé |
| `test_release.py` échoue encore à la fin | Lancez `git restore deploy/cloudrun/service.yaml` |

## Pour aller plus loin

Lisez hors ligne `docs/getting-started.md`, `docs/known-limits.md` et `docs/failure-review.md` pour récapituler l'architecture complète et les limites connues de l'agent.

## À retenir

- Tout au long de la formation, vous avez assemblé un agent d'enquête outillé, borné par un schéma, enrichi par le RAG et évalué de façon reproductible.
- Une démonstration déterministe et des manifestes durcis (non-root, jeton requis, réseau filtré) sécurisent la livraison, mais ne remplacent jamais la validation sur de vraies données ni la confirmation humaine.
