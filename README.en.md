[🇧🇷 Português](README.md) · 🇺🇸 English

# Pomar Control Center

The two-switch panel in the menu bar, like macOS Tahoe: an editable grid of controls, Wi-Fi, Bluetooth, Focus, Display, Sound and Now Playing.

Part of **[Pomar OS](https://github.com/Pomar-OS/pomar-os)**, which brings the Mac way of working to any computer running Ubuntu 24.04, especially old Macs. Development happens in `pomar-os`; this repository is a copy synced on every release, for anyone who wants to study or reuse just this program. The interface is in Brazilian Portuguese (in Pomar OS this app is called **Central de Controle**).

![Control Center](https://raw.githubusercontent.com/Pomar-OS/pomar-os/main/docs/imagens/central-de-controle.webp)

## What it does

- A grid of controls like macOS Tahoe, in small, medium, large and wide sizes
- “Edit Controls”: add, remove, resize and drag to reorder; your layout is kept
- Click the circle to toggle; click the name for details: networks, Bluetooth devices, Focus modes with a duration, Display (brightness, Dark Mode, Night Shift), Sound (volume and output), Now Playing, Accessibility and Battery
- Sound: outputs with the same names as in Settings ▸ Sound
- Connectivity with Wi-Fi, Bluetooth and [Compartilhar](compartilhar.en.md) (Share, i.e. Tossbox), stacked as on the Mac
- Privacy indicators: a green dot while the camera is in use and an orange one for the microphone, naming the app
- Now Playing: controls any player (MPRIS)
- Opens instantly because it stays resident; the symbols are drawn by the app itself

## Use

The easiest way is to install the whole of Pomar OS: see the [install guide](https://github.com/Pomar-OS/pomar-os/blob/main/docs/INSTALL.en.md).

To study or run just this program on Ubuntu 24.04 with KDE Plasma 5, the code is in `src/` (with `src/comum/`, the library shared by the apps). Dependencies for each app are listed in step `75-macos.sh` of pomar-os.

The names shown on screen come from the brand package (`src/comum/marca.py`).

## Tests

The `teste_*.py` files run headless (`QT_QPA_PLATFORM=offscreen`) with fake data and services.

## License and authors

GPL-3.0. Created by **Alan Grossi** and **Claude** (Anthropic), 2026.

