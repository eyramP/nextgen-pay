/** Returns whether it worked */
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // Browsers leave the clipboard out over plain http, like on the shop's Wi-Fi
    const field = document.createElement("textarea");
    field.value = text;
    field.readOnly = true; // keeps the phone's keyboard closed
    field.style.position = "fixed";
    field.style.opacity = "0";
    const focused = document.activeElement;
    document.body.append(field);
    field.select();
    const copied = document.execCommand("copy");
    field.remove();
    if (focused instanceof HTMLElement) focused.focus();
    return copied;
  }
}
