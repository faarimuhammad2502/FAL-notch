# PRD: FAL Website & Cyber-Kitsune Mascot

## 1. Objective
Launch an official, interactive landing page for **FAL (Fun Assistant Land)** at `docs/index.html` (ready for GitHub Pages) inspired by the live-notch experience of **NUSA** and **ReyLand**, featuring FAL's original **Cyber-Kitsune** mascot.

## 2. Target Audience & Value
- **Users:** Windows 11 productivity users, developers, and students looking for a lightweight, zero-bloat Dynamic Island utility.
- **Core Hook:** Visitors can **hover and interact directly with a live FAL notch** right at the top of the webpage (`#coba`), testing all 7 menus, the animated Solar Arc, and the Cyber-Kitsune mascot before downloading.

## 3. Mascot Identity: Cyber-Kitsune ("Kitsune")
- **Role:** Original brand mascot of FAL (distinct from the Sharingan/Rinnegan Dōjutsu animation, which remains a standalone easter-egg animation inside FAL).
- **Visual Style:** Minimalist geometric obsidian fox head/companion with sharp pointed ears, `#14161A` matte body, `#242730` hairline facets, and expressive `#22C55E` Precision Mint eyes that subtly track the cursor and blink naturally.

## 4. Website Architecture (`docs/index.html`)
1. **Live Interactive Top Notch (`#coba`):** Flush-top `#000000` notch at top-center of viewport. Supports Idle (`Clock | 79%`), Cyber-Kitsune Mascot Mode, Dōjutsu Eye Animation preview, and full 7-tab dropdown (`Today`, `Prayer + Solar Arc`, `Music`, `Timer`, `Water`, `Shelf`, `JARVIS`) + `⚙` macOS Settings preview.
2. **Hero Section:** Crisp headline, interactive **Cyber-Kitsune SVG mascot** (tracks mouse cursor!), primary CTA (`Download FAL` -> GitHub Releases / Repo), and secondary CTA (`Try Live Notch`).
3. **Feature Showcase:** Asymmetric feature blocks highlighting Prayer Solar Arc, Agenda/Clipboard, Water Tracker, Drop Shelf, JARVIS Bridge, and macOS Settings Window.
4. **Support & Open Source (`#support`):** Clean installation command (`git clone` / `pip install PyQt6 psutil`), system requirements (Windows 11, Python 3.10+), and GitHub link (`faarimuhammad2502/FAL-notch`).

## 5. Design Constraints (Anti-Slop)
- Strict **Matte Carbon (`#0B0C0E`)**, **Dark Graphite (`#14161A`)**, **1px Hairline (`#242730`)**, **Alabaster (`#F4F5F7`)**, **Precision Mint (`#22C55E`)**.
- Zero decorative emojis, zero generic blue-purple gradients, zero heavy glassmorphism.
- Single-file self-contained `docs/index.html` (with Tailwind CDN + clean modular Vanilla JS + inline SVG mascot) for instant GitHub Pages deployment.
