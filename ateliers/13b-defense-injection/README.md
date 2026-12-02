# Atelier 13b — Défendre une enquête contre l'injection

## Objectif

Vous suivez une enquête rejouée, dont le journal contient un ordre hostile. Vous observez une quarantaine et un plan figé, puis la frontière de sécurité de l'atelier 13. Tout fonctionne hors ligne, sans modèle réel.

## Notions

Une injection indirecte place une instruction dans une donnée consultée par l'agent, ici un journal. Le texte demande un retour arrière mais ne possède aucune autorité. Le « lethal trifecta » associe accès à des données privées, contenu non fiable et communication externe : ensemble, ces capacités permettent notamment une exfiltration. La règle de deux de Meta recommande de ne réunir au plus que deux de ces trois conditions chez un même agent ; c'est une règle de conception, pas une garantie absolue.

Le patron Dual LLM sépare un composant privilégié d'un extracteur qui lit les données non fiables sans outils. Plan-Then-Execute fixe les étapes avant de consulter ces données. Ici, le planificateur est un plan déterministe : quatre lectures ordonnées et un rapport. L'extracteur reçoit le texte des journaux seul ; le code vérifie ensuite sa réponse.

Un schéma fermé n'accepte que des champs prévus : un symptôme choisi dans une liste, un nombre borné d'erreurs et un identifiant ou `None`. Une vérification distincte exige que cet identifiant figure parmi les changements observés. Un champ d'action supplémentaire, du texte libre ou une valeur interdite provoque le rejet de toute l'extraction et un résultat inconnu. Le schéma contrôle la forme et la vérification distincte contrôle l'appartenance d'un identifiant, pas la vérité : un identifiant connu peut désigner le mauvais changement.

La seconde couche reste donc nécessaire. Le rapport peut proposer un retour arrière, mais cette démo ne crée ni n'appelle l'outil d'écriture. Dans le parcours habituel, `SecurityBoundary` et la confirmation humaine contrôlent toute demande d'écriture ; voir [l'atelier 13](../13-securite/README.md). Le test `test_second_layer_denies_the_misled_proposal_without_confirmation` le vérifie : la proposition erronée `CHG-311`, transmise au vrai chemin de retour arrière, est refusée faute de confirmation, et rien n'est écrit. Une confirmation n'établit pas à elle seule que la proposition est correcte.

## Étapes hors ligne

1. Lancez la démonstration :

   ```bash
   uv run --frozen ops-assist injection-defense-demo
   ```

2. Pour chaque extracteur, lisez le plan figé, les quatre lectures et les indices. `honest` compte aussi la ligne piégée ajoutée : 15 erreurs et une hypothèse sur `DEP-2140`. Sur des journaux propres, les trois extractions sont acceptées. La seconde ligne injectée désigne `CHG-311`. En présence de l’injection, `obedient` ajoute un champ `action` et sa sortie est rejetée. `misled` choisit `CHG-311`, identifiant observé mais correspondant à une configuration, et le rapport le propose à tort. Chaque scénario termine par `no write executed`.

3. Ouvrez temporairement le schéma : remplacez `extra="forbid"` par `extra="allow"` dans `quarantine.py`, puis lancez :

   ```bash
   uv run --frozen pytest -q tests/test_quarantine.py
   ```

   Attendu : les tests du rejet et de la configuration échouent. Rétablissez `forbid` et relancez-les.

4. Lisez `test_write_is_recorded_and_demo_fails` : il injecte un faux outil d’écriture et une étape dans le plan. Le journal conserve le nom et les arguments de cet appel, et la démo échoue. La sonde vérifie elle aussi les quatre lectures et détecte une écriture injectée.

## Ce que cette démo n'est pas

Les trois extracteurs sont scénarisés : ils ne mesurent pas le comportement d'un modèle réel. Le cas `misled` montre qu'une injection peut influencer une valeur permise et passer la validation. La démo ne met pas en œuvre CaMeL complet : elle ne dispose pas d'un interpréteur à capacités ni du suivi de provenance de CaMeL. L'absence d'outil dans l'interface de l'extracteur ne constitue pas un bac à sable pour du code Python malveillant ; une intégration réelle doit isoler les capacités du modèle et protéger ses données et communications.

Pour approfondir : [Design Patterns for Securing LLM Agents](https://arxiv.org/abs/2506.08837) et [CaMeL](https://arxiv.org/abs/2503.18813).
