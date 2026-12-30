"""Colours, type and building blocks shared by CIM's pages (the dashboard, the approval page).

The typeface is Atkinson Hyperlegible Next, drawn for readers with low vision. The dashboard
serves it from this package, because the lab machines have no internet. Where it is missing,
the system font takes over.
Light colours are the default; `data-theme="dark"` on the root element switches to dark. Each
text and background pair keeps the 4.5:1 contrast of WCAG 2.2 AA, and no state is shown by
colour alone: a word and a shape always go with it.
"""

BASE_CSS = """
:root {
  color-scheme: light;
  --page: #ffffff;
  --card: #ffffff;
  --sunk: #edf1ee;
  --ink: #18211d;
  --ink-2: #4b5751;
  --line: #d2dad5;
  --control: #6d7b74;
  --accent: #17543f;
  --accent-ink: #ffffff;
  --rail: #153a2e;
  --rail-ink: #ffffff;
  --rail-ink-2: #bdd0c7;
  --ok: #1d6a3c;
  --ok-soft: #e4f1e8;
  --info: #2b588c;
  --info-soft: #e7eef7;
  --warn: #8a4b00;
  --warn-soft: #fbeed8;
  --bad: #a81f24;
  --bad-soft: #fae6e4;
  --radius: 6px;
  --sans: "Atkinson Hyperlegible Next", system-ui, -apple-system, "Segoe UI", Roboto, "Noto Sans",
    Ubuntu, Arial, sans-serif;
  --mono: ui-monospace, "SFMono-Regular", Menlo, Consolas, "Liberation Mono", monospace;
}
:root[data-theme="dark"] {
  color-scheme: dark;
  --page: #1a211e;
  --card: #1a211e;
  --sunk: #28322d;
  --ink: #eef2ef;
  --ink-2: #b6c2bb;
  --line: #38443e;
  --control: #87968e;
  --accent: #8fd0b4;
  --accent-ink: #10291f;
  --rail: #0f2a21;
  --rail-ink: #ffffff;
  --rail-ink-2: #a9c1b6;
  --ok: #8ad3a3;
  --ok-soft: #1e3828;
  --info: #a3c6ee;
  --info-soft: #1f3247;
  --warn: #f2bd6b;
  --warn-soft: #3d2f16;
  --bad: #ffa8a1;
  --bad-soft: #472321;
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; scroll-padding-top: 1rem; }
body {
  margin: 0;
  min-height: 100vh;
  color: var(--ink);
  background: var(--page);
  font: 1rem/1.5 var(--sans);
}
h1, h2, h3, h4, p, ul, ol, dl, dd { margin: 0; padding: 0; }
ul, ol { list-style: none; }
h1, h2, h3 { line-height: 1.25; text-wrap: balance; }
h2 { font-size: 1.375rem; }
h3 { font-size: 1.0625rem; }
a { color: var(--accent); text-underline-offset: 0.2em; }
code, pre { font-family: var(--mono); font-size: 0.875rem; }
button, .button, input, select {
  min-height: 2.75rem;
  padding: 0.5rem 1rem;
  font: inherit;
  font-weight: 600;
  color: var(--ink);
  background: var(--card);
  border: 1px solid var(--control);
  border-radius: var(--radius);
  cursor: pointer;
}
button { cursor: pointer; }
input, select { font-weight: 400; cursor: auto; }
button:hover:not(:disabled) { background: var(--sunk); }
button.primary { color: var(--accent-ink); background: var(--accent); border-color: var(--accent); }
button.primary:hover:not(:disabled) { background: var(--accent); text-decoration: underline; }
button:disabled { opacity: 0.5; cursor: not-allowed; }
::selection { color: var(--accent-ink); background: var(--accent); }
:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; border-radius: 4px; }
summary { cursor: pointer; min-height: 2rem; padding: 0.25rem 0; font-weight: 600; }
.card { background: var(--card); border: 1px solid var(--line); border-radius: var(--radius); }
.quiet { color: var(--ink-2); }
.state {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  font-size: 0.9375rem;
  font-weight: 600;
  white-space: nowrap;
}
.state svg { width: 1.25rem; height: 1.25rem; flex: none; }
.state.attention { color: var(--warn); }
.state.learning { color: var(--info); }
.state.normal { color: var(--ok); }
.state.broken { color: var(--bad); }
.hidden {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
  white-space: nowrap;
}
.skip {
  position: absolute;
  left: 1rem;
  top: -5rem;
  z-index: 5;
  padding: 0.75rem 1rem;
  background: var(--card);
  border: 2px solid var(--accent);
}
.skip:focus { top: 1rem; }
@media (forced-colors: active) {
  .card, .state, button { border: 1px solid; }
}
"""
