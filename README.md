# Discord Profile Presets

Sauvegarde ton profil Discord (pseudo, avatar, bannière, pronoms, couleurs…) dans des **presets**, et repasse de l'un à l'autre en une commande.

Le script parle directement à l'API Discord, donc il marche **avec n'importe quel client**, y compris le nouveau client Phoenix (Rust), où les client mods comme Vencord ou BetterDiscord ne peuvent pas tourner.

> [!WARNING]
> **Ce script utilise ton compte via l'API, ce qui est contraire aux Conditions d'utilisation de Discord.** Ton compte peut être limité ou suspendu, même si c'est peu probable pour un usage occasionnel. Il passe aussi par des endpoints non documentés qui peuvent changer sans prévenir. Lis la section [Avertissement](#avertissement) avant de l'utiliser.

- Un seul fichier Python, **aucune dépendance** (Python 3.8+)
- Menu interactif, ou commandes pour les scripts et raccourcis
- **Un fichier `.json` par preset**, images comprises : facile à copier, renommer ou sauvegarder
- Le token n'est **jamais enregistré** sur le disque

```
  Discord Profile Presets v1.0.0
  Dossier : C:\Users\toi\discord-profile-presets\presets

  1  Sauvegarder mon profil actuel
  2  Appliquer un preset
  3  Voir un preset
  4  Supprimer un preset
  5  Ouvrir le dossier des presets
  0  Quitter
```

## Installation

1. Installe [Python 3.8+](https://www.python.org/downloads/). Sur Windows, coche « Add Python to PATH ».
2. Télécharge `discord_presets.py` (bouton **Code → Download ZIP**, ou `git clone`).
3. Lance-le :

```
python discord_presets.py
```

## Utilisation

### Menu interactif

Lance le script sans argument et laisse-toi guider. Le token est demandé une fois par session.

### Commandes

```
python discord_presets.py save gaming            # sauve ton profil actuel
python discord_presets.py save gaming --bio      # ... en incluant la bio
python discord_presets.py apply gaming           # réapplique le preset
python discord_presets.py apply gaming --no-avatar --no-banner
python discord_presets.py list                   # liste les presets
python discord_presets.py show gaming            # détails d'un preset
python discord_presets.py delete gaming
python discord_presets.py open                   # ouvre le dossier des presets
```

| Option | Effet |
|---|---|
| `save --bio` | Sauve aussi la bio. Par défaut elle n'est pas sauvée, et `apply` laisse alors ta bio actuelle intacte. |
| `save -y` / `delete -y` | Pas de confirmation |
| `apply --no-avatar` | Ne change pas l'avatar (pratique : Discord limite le nombre de changements d'avatar) |
| `apply --no-banner` | Ne change pas la bannière |
| `--dir DOSSIER` | Utilise un autre dossier de presets (à mettre avant la commande) |

## Ce qui est sauvé

| Élément | Sauvé | Remarque |
|---|---|---|
| Pseudo d'affichage | ✅ | |
| Avatar | ✅ | PNG, ou GIF s'il est animé |
| Bannière | ✅ | PNG ou GIF |
| Pronoms | ✅ | |
| Couleur d'accent, couleurs de thème | ✅ | Les couleurs de thème demandent Nitro |
| Bio | ⚙️ | Seulement avec `--bio` |
| Déco d'avatar, effet de profil | ⚠️ | Au mieux : seulement si tu les possèdes encore |
| Profils de serveur | ❌ | Pas encore |

## Le token

Le script a besoin de ton token pour lire et modifier ton profil. Il te le demande à chaque session (la saisie est invisible) et ne l'écrit nulle part.

Pour le trouver :

1. Ouvre [discord.com/app](https://discord.com/app) dans ton navigateur et connecte-toi.
2. Appuie sur **F12**, puis va dans l'onglet **Réseau** (Network).
3. Filtre sur `api`, clique sur une requête, et copie la valeur de l'en-tête **`Authorization`** dans les en-têtes de la requête.

> ⚠️ **Ton token donne un accès complet à ton compte.** Ne le partage jamais, ne le colle dans aucun fichier du repo, et ne le donne à personne qui te le demande « pour t'aider ». Si tu penses qu'il a fuité, change ton mot de passe : ça le révoque.

Pour ne pas avoir à le recoller, tu peux le mettre dans la variable d'environnement `DISCORD_TOKEN` de ta session.

## Où sont les presets ?

Par défaut, dans un dossier `presets/` à côté du script. Pour en utiliser un autre :

- pour une seule commande : `python discord_presets.py --dir "D:\Discord\presets" list` ;
- de façon permanente : avec la variable d'environnement `DISCORD_PRESETS_DIR`.

Windows : `setx DISCORD_PRESETS_DIR "D:\Discord\presets"`
macOS/Linux : `export DISCORD_PRESETS_DIR=~/Discord/presets` dans ton `.bashrc` ou `.zshrc`

Astuce : un dossier dans OneDrive, Google Drive ou Dropbox te permet de retrouver tes presets sur tous tes PC.

### Format d'un preset

```json
{
  "format": 1,
  "saved_at": "2026-12-20T19:40:00",
  "global_name": "TonPseudo",
  "pronouns": "il/lui",
  "accent_color": 16711680,
  "theme_colors": [1234567, 7654321],
  "avatar": "data:image/gif;base64,R0lGODlh...",
  "banner": "data:image/png;base64,iVBORw0..."
}
```

- Les couleurs sont des entiers RVB, comme dans l'API Discord (`16711680` = `#FF0000`).
- Les images sont stockées en base64 dans le fichier.
- `null` signifie « rien » : appliquer un preset avec `"banner": null` retire ta bannière.
- La clé `bio` n'apparaît que si le preset a été sauvé avec `--bio`.

## Problèmes courants

- **« Token invalide ou expiré »** : récupère un nouveau token. Il change quand tu changes de mot de passe ou que tu te déconnectes partout.
- **« Discord demande un captcha »** : Discord veut une vérification pour ce changement. Fais une modif à la main dans l'app, puis réessaie plus tard.
- **Le script attend tout seul** : c'est une limite de débit de Discord. Il patiente puis reprend.
- **Le profil ne change pas à l'écran** : rafraîchis Discord (Ctrl+R), ou attends quelques secondes.

## Avertissement

Ce projet n'est **ni affilié, ni approuvé, ni soutenu par Discord Inc.** « Discord » est une marque de Discord Inc., citée ici uniquement pour décrire ce que fait l'outil.

- **Conditions d'utilisation.** Utiliser un compte utilisateur à travers l'API, en dehors du client officiel, est interdit par les [Conditions d'utilisation de Discord](https://discord.com/terms) (c'est ce qu'on appelle un « self-bot »). Discord peut limiter, bloquer ou **suspendre définitivement** un compte qui le fait. Si ton compte compte beaucoup pour toi, ne prends pas le risque.
- **API non officielle.** Les endpoints de profil utilisés ici ne sont pas documentés publiquement par Discord. Ils peuvent changer ou disparaître à tout moment, et le script cessera alors de marcher, en partie ou complètement. Avant de t'y fier, fais un `save` puis un `apply` du même preset pour vérifier que ton profil revient à l'identique.
- **Usage raisonnable.** Le script ne fait rien de plus que ce que tu ferais à la main dans les paramètres, mais Discord surveille les changements répétés (limites de débit, captchas). Change de preset de temps en temps, jamais en boucle, et ne le lance pas sur plusieurs comptes.
- **Aucune garantie.** Le logiciel est fourni « tel quel », sans garantie d'aucune sorte (voir la [licence MIT](LICENSE)). Tu l'utilises sous ta seule responsabilité. L'auteur n'est pas responsable de ce qui pourrait arriver à ton compte ou à tes données.

## Licence

[MIT](LICENSE)
