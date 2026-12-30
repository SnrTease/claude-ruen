# Linux hotkey

[`ruen-hotkey.sh`](ruen-hotkey.sh) reads the current selection, runs `ruen`, and
puts the result on the clipboard. You paste it yourself.

1. Install a clipboard tool: `wl-clipboard` (Wayland) or `xclip` (X11).
   `notify-send` is optional and used for notifications.
2. Copy the script and make it executable:

   ```sh
   install -Dm755 ruen-hotkey.sh ~/.local/bin/ruen-hotkey.sh
   ```

3. Bind it to a key:
   - **GNOME**: Settings → Keyboard → View and Customize Shortcuts → Custom Shortcuts
   - **KDE Plasma**: System Settings → Keyboard → Shortcuts → Add New → Command or Script
   - **sway**: `bindsym Ctrl+Mod1+r exec ~/.local/bin/ruen-hotkey.sh`
   - **i3**: `bindsym Ctrl+Mod1+r exec --no-startup-id ~/.local/bin/ruen-hotkey.sh`

The desktop session must see `GEMINI_API_KEY` and `ruen`. Variables exported in
`~/.bashrc` usually do not reach it: export the key from `~/.profile` (and log in
again), and set `RUEN` in the script to the output of `command -v ruen` if needed.

Reading the primary selection depends on the application and, on Wayland, on the
compositor. If it does not work for you, copy the text and run `ruen -c` instead.
