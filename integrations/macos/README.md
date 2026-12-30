# macOS hotkey (Shortcuts)

A Shortcuts quick action can replace the selected text and needs no extra software.

1. Store the key in the Keychain (the command asks for the value):

   ```sh
   security add-generic-password -a "$USER" -s GEMINI_API_KEY -w
   ```

2. Find the full path of `ruen`: `command -v ruen`.
3. In **Shortcuts**, create a shortcut. In its details, enable **Use as Quick Action**
   and **Services Menu**, and set it to receive **Text**.
4. Add **Run Shell Script** (allow scripts in Shortcuts settings if asked), with
   shell `zsh`, input **Shortcut Input**, and pass input **to stdin**:

   ```sh
   export GEMINI_API_KEY="$(security find-generic-password -s GEMINI_API_KEY -w)"
   "$HOME/.local/bin/ruen"   # use the path from step 2
   ```

5. Add **Stop and Output** with the shell script result.
6. Assign a key in the shortcut details: **Add Keyboard Shortcut**.

Select text in an editable field and press the key. Apps without Services support
(many terminals) cannot use this: copy the text and run `ruen -c` instead.
Menu names vary a little between macOS versions.
