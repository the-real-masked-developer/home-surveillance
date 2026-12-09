# 📹 home-surveillance

Transformez la webcam de votre ordinateur portable en caméra de vidéosurveillance :

- **Détection de mouvement** (en ignorant les changements de lumière).
- **Notification sur l'iPhone**, avec une photo du mouvement, même hors de chez vous (app **ntfy**, gratuite).
- **Un appui sur la notification ouvre le direct** de la webcam dans Safari.
- **Enregistrement automatique** de chaque mouvement (3 s avant → 8 s après), en MP4 lisible sur iPhone,
  classé par jour, avec suppression automatique des vieux clips.
- **Activer / désactiver** la surveillance à distance depuis le téléphone.
- Démarrage automatique avec l'ordinateur, et blocage de la mise en veille pendant la surveillance.
- Interface protégée par mot de passe, pensée pour l'iPhone (ajoutable à l'écran d'accueil).

Fonctionne sous **Windows**, **macOS** et **Linux** (Python 3.11 ou plus récent).

```
 Ordinateur portable                              iPhone
┌──────────────────────┐   1. notification   ┌──────────────┐
│ webcam → détection   │ ──── ntfy.sh ─────▶ │  app ntfy    │
│ → enregistrement MP4 │                     │      │ appui │
│ → serveur web :8000  │ ◀── 2. Tailscale ── │   Safari     │
└──────────────────────┘    (VPN privé)      └──────────────┘
```

---

## 1. Installation sur l'ordinateur portable

### Windows

1. Installez **Python** depuis <https://www.python.org/downloads/> (cochez **« Add python.exe to PATH »**).
2. Téléchargez ce dépôt (bouton vert **Code → Download ZIP**, puis décompressez-le), ou `git clone`.
3. Clic droit sur `scripts\install-windows.ps1` → **Exécuter avec PowerShell**.
   (Si Windows bloque : ouvrez PowerShell dans le dossier et tapez
   `powershell -ExecutionPolicy Bypass -File scripts\install-windows.ps1`.)

Le script installe les dépendances, vous demande un **mot de passe** pour l'interface, crée
`config.toml`, affiche votre **sujet ntfy secret** (notez-le), et programme le lancement
automatique à chaque ouverture de session.

### macOS / Linux

```bash
./scripts/install-linux-mac.sh
```

### Vérifier

Ouvrez <http://localhost:8000> sur l'ordinateur, connectez-vous avec `admin` et votre mot de passe :
vous devez voir la webcam.

> Lancement manuel (avec les messages à l'écran) : `scripts\start-windows.bat` sous Windows, ou
> `.venv/bin/python -m homesurv` ailleurs. Journal : `data/logs/surveillance.log`.

---

## 2. Notifications sur l'iPhone (ntfy)

1. Installez l'app **ntfy** depuis l'App Store.
2. Dans l'app : **+** → saisissez le **sujet** affiché à l'installation (aussi présent dans
   `config.toml`, ligne `topic = "surveillance-…"`) → serveur par défaut `ntfy.sh` → **S'abonner**.
3. Autorisez les notifications quand l'iPhone le demande.
4. Testez : bouton **🔔 Tester la notification** dans l'interface, ou `python -m homesurv test-notify`.

Le sujet fait office de mot de passe pour les notifications : ne le partagez pas.

Toucher la notification ouvre le **direct**. En appui long, deux boutons : **Direct** et
**Enregistrements** (qui ouvre directement le clip de l'événement).

---

## 3. Voir la caméra depuis l'extérieur (Tailscale)

Votre iPhone doit pouvoir joindre l'ordinateur quand vous n'êtes pas chez vous. La solution
la plus simple **et sûre** est **Tailscale** (gratuit), un VPN privé entre vos appareils :
rien n'est ouvert sur Internet, pas de réglage de box.

1. Installez Tailscale sur l'ordinateur (<https://tailscale.com/download>) et connectez-vous.
2. Installez **Tailscale** sur l'iPhone (App Store) avec **le même compte**.
3. Sur l'iPhone, dans Tailscale → réglages → activez **VPN On Demand** (toujours connecté),
   sinon le lien de la notification ne fonctionnera pas tant que le VPN est coupé.
4. Notez le nom de l'ordinateur dans Tailscale (ex. `mon-pc`) et mettez dans `config.toml` :
   ```toml
   [web]
   public_url = "http://mon-pc:8000"
   ```
   (ou l'adresse `http://100.x.y.z:8000` affichée par Tailscale).
5. Redémarrez l'application (ou l'ordinateur).

**Bonus HTTPS** (recommandé) : sur l'ordinateur, lancez `tailscale serve --bg 8000`. Tailscale
affiche une adresse du type `https://mon-pc.tailnet-xxxx.ts.net` : utilisez-la comme `public_url`.

**Astuce :** dans Safari, ouvrez votre `public_url`, puis **Partager → Sur l'écran d'accueil** :
vous aurez une icône « Surveillance » comme une vraie app.

> ⚠️ N'ouvrez pas le port 8000 directement sur votre box (redirection de port) : la connexion
> ne serait pas chiffrée. Utilisez Tailscale (ou un tunnel HTTPS type Cloudflare Tunnel).

---

## 4. « Démarrer l'ordinateur à distance » : ce qui est possible

Soyons honnêtes : **un ordinateur éteint ne peut pas être allumé depuis Internet** à lui seul.
Voici les solutions, de la plus fiable à la moins fiable :

| Solution | Fiabilité | Comment |
|---|---|---|
| **Le laisser allumé, et activer/désactiver la surveillance depuis l'iPhone** | ⭐⭐⭐ | Recommandé. L'app empêche la mise en veille ; l'interrupteur « Surveillance » de la page Direct coupe détection, notifications et enregistrement quand vous êtes chez vous. Consommation faible (écran éteint). |
| **Rallumage automatique** | ⭐⭐⭐ | Pour qu'il reparte seul après une coupure / un redémarrage : activez la **connexion automatique** de Windows (`netplwiz` → décocher « Les utilisateurs doivent entrer un nom… ») ; la surveillance démarre alors toute seule. Certains BIOS ont une option « Power on AC » / « Wake on AC » pour s'allumer quand le chargeur est branché. |
| **Réveil depuis la veille (Wake-on-LAN)** | ⭐⭐ | Mettre le PC en **veille** (pas éteint), **branché en Ethernet** (le WoL en Wi-Fi fonctionne rarement), avec « Wake on LAN » activé dans le BIOS et dans le gestionnaire de périphériques (carte réseau → Gestion de l'alimentation). Le « paquet magique » doit être envoyé **depuis votre réseau local** : certaines box (ex. Freebox) proposent le réveil d'un appareil dans leur appli, sinon un appareil toujours allumé (Raspberry Pi avec Tailscale) peut lancer `python -m homesurv wake AA:BB:CC:DD:EE:FF`. |

Réglages d'alimentation conseillés (Windows → Paramètres → Système → Alimentation) :
- Mise en veille : **Jamais** quand l'ordinateur est branché (l'app l'empêche déjà, mais c'est plus sûr).
- « Lorsque je ferme le capot » : **Ne rien faire**… mais gardez l'écran **ouvert** : la webcam est dedans ! 😉
- Laissez le chargeur branché.

---

## 5. Utilisation

- **Direct** : flux en temps réel, cadres rouges autour de ce qui bouge, badge **REC** pendant un
  enregistrement, interrupteur de surveillance, photo instantanée.
- **Enregistrements** : un onglet par jour, la vignette de chaque événement, lecture, téléchargement
  et suppression. Les clips sont dans le dossier `recordings/AAAA-MM-JJ/` de l'ordinateur.

## 6. Réglages (`config.toml`)

Les options sont commentées dans [`config.example.toml`](config.example.toml). Les plus utiles :

| Problème | Réglage |
|---|---|
| Trop d'alertes (ombres, rideaux…) | augmenter `motion.min_area` (ex. `0.02`) ou `motion.threshold` (ex. `35`) |
| Mouvements manqués | diminuer `motion.min_area` (ex. `0.002`) ou `motion.min_frames` |
| Trop de notifications | augmenter `notify.cooldown_seconds` |
| Pas de photo envoyée via ntfy.sh (vie privée) | `notify.ntfy.attach_snapshot = false` |
| Plusieurs caméras / mauvaise caméra | `camera.source = 1` (ou 2…) |
| Caméra lente à démarrer sous Windows | `camera.backend = "msmf"` ou `"dshow"` |
| Garder les vidéos plus longtemps | `recording.retention_days`, `recording.max_disk_gb` |

Redémarrez l'application après une modification (sous Windows : Planificateur de tâches →
HomeSurveillance → Terminer puis Exécuter, ou redémarrez la session).

Notifications par **Telegram** possibles en plus/à la place de ntfy : section `[notify.telegram]`
(créez un bot avec @BotFather, récupérez votre `chat_id` avec @userinfobot).

## 7. Sécurité et vie privée

- L'interface exige un mot de passe (stocké haché), bloque 5 minutes après 5 échecs, et
  protège les actions (suppression, activation) contre les requêtes forgées.
- Tout reste sur votre ordinateur. Seule la notification (et sa photo, si `attach_snapshot`) transite
  par ntfy.sh. Vous pouvez héberger votre propre serveur ntfy (`notify.ntfy.server`).
- Informez les personnes qui vivent chez vous ou y passent (aide à domicile…) que la caméra est
  active : filmer quelqu'un à son insu, même chez soi, peut être illégal.

## 8. Dépannage

- **« Caméra indisponible »** : une autre application (Teams, Zoom…) utilise peut-être la webcam ;
  sous Windows, vérifiez Paramètres → Confidentialité → Caméra (« Autoriser les applications de bureau »).
- **Le lien de la notification ne s'ouvre pas** : Tailscale est-il connecté sur l'iPhone ?
  `public_url` est-il correct ? Essayez l'adresse dans Safari.
- **Pas de notification** : bouton « Tester la notification » ; vérifiez le sujet dans l'app ntfy
  et que les notifications ntfy sont autorisées dans les réglages de l'iPhone.
- **Mot de passe oublié** : `python -m homesurv hash-password`, puis collez le résultat dans
  `password_hash` de `config.toml`.
- **Essayer sans webcam** : `camera.source = "test"` affiche une image de test avec un carré qui bouge.

## Développement

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt pytest
.venv/bin/python -m pytest
```

Structure : `homesurv/engine.py` (boucle de capture), `motion.py` (détection), `recorder.py`
(MP4 H.264 via ffmpeg), `notifier.py` (ntfy/Telegram), `web.py` + `templates/` (interface),
`storage.py` (clips et nettoyage), `power.py` (anti-veille).
