export function el<K extends keyof HTMLElementTagNameMap>(
  tag: K, className = "", ...children: (Node | string | null | undefined)[]
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  for (const child of children) if (child != null) node.append(child);
  return node;
}

export function action(label: string, run: () => void, className = "", disabled = false): HTMLButtonElement {
  const button = el("button", className, label);
  button.type = "button";
  button.disabled = disabled;
  button.addEventListener("click", run);
  return button;
}

export function field(label: string, control: HTMLElement): HTMLLabelElement {
  return el("label", "field", el("span", "", label), control);
}

export function input(value = "", type = "text", placeholder = ""): HTMLInputElement {
  const control = el("input");
  control.type = type;
  control.value = value;
  control.placeholder = placeholder;
  return control;
}

export function select<T extends string>(choices: [T, string][], value?: T): HTMLSelectElement {
  const control = el("select");
  for (const [key, text] of choices) {
    const option = el("option", "", text);
    option.value = key;
    control.append(option);
  }
  if (value) control.value = value;
  return control;
}

export function toggle(label: string, initial: boolean, onChange?: (value: boolean) => void): HTMLLabelElement {
  const box = input("", "checkbox");
  box.checked = initial;
  if (onChange) box.addEventListener("change", () => onChange(box.checked));
  return el("label", "toggle", box, el("span", "", label));
}

export function link(label: string, url: string): HTMLAnchorElement {
  const anchor = el("a", "button", label);
  anchor.href = url;
  return anchor;
}

export function svg<K extends keyof SVGElementTagNameMap>(tag: K, attrs: Record<string, string | number> = {}): SVGElementTagNameMap[K] {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
  return node;
}

export function store<T>(key: string, fallback: T): T {
  try { return JSON.parse(localStorage.getItem(key) ?? "null") as T ?? fallback; }
  catch { return fallback; }
}

export function remember(key: string, value: unknown): void {
  try { localStorage.setItem(key, JSON.stringify(value)); }
  catch { /* Storage can be disabled by the browser. */ }
}

const session = new URLSearchParams(location.hash.slice(1)).get("session");
if (session) {
  sessionStorage.setItem("slopepack-session", session);
  history.replaceState(null, "", location.pathname);
}

export class StudioRequestError extends Error {
  constructor(
    readonly code: string,
    message: string,
    readonly status = 0,
    readonly retryable = false,
  ) {
    super(message);
    this.name = "StudioRequestError";
  }
}

export async function request(path: string, method = "GET", data?: unknown, file?: File, role?: string): Promise<Response> {
  const headers: Record<string, string> = { "X-Studio-Session": sessionStorage.getItem("slopepack-session") ?? "" };
  if (data !== undefined) headers["Content-Type"] = "application/json";
  if (file && role) {
    headers["X-Studio-File-Name"] = file.name;
    headers["X-Studio-File-Role"] = role;
  }
  let response: Response;
  try {
    response = await fetch("/api/v1" + path, {
      headers, method, body: file ?? (data === undefined ? undefined : JSON.stringify(data)),
    });
  } catch (error) {
    if (!(error instanceof TypeError)) throw error;
    throw new StudioRequestError("offline", "Studio can't reach its launcher. It may have been closed.");
  }
  if (!response.ok) {
    let result: { code?: string; message?: string; retryable?: boolean; issues?: { field: string; message: string }[] } = {};
    try { result = await response.json(); }
    catch { result = { message: `Studio returned an unexpected response (${response.status}).` }; }
    const message = [result.message ?? "Studio could not complete this action.",
      ...(result.issues ?? []).map(i => `${i.field} – ${i.message}`)].join(" ");
    const code = result.code ?? "unknown";
    if (code === "session") window.dispatchEvent(new Event("studio:disconnected"));
    throw new StudioRequestError(code, message, response.status, result.retryable ?? false);
  }
  return response;
}

export async function json<T>(path: string, method = "GET", data?: unknown): Promise<T> {
  return (await request(path, method, data)).json() as Promise<T>;
}

export function showError(error: unknown): string {
  return error instanceof Error ? error.message : "Studio could not complete this action.";
}

export function replace(target: HTMLElement, ...children: (Node | string | null | undefined)[]): void {
  target.replaceChildren(...children.filter((item): item is Node | string => item != null));
}
