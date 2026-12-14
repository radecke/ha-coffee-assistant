// A stand-in for the DOM parts the brew card's persistent charts use (no
// browser): SVG elements with attributes and children, a box that holds them,
// and the markup they add up to (``innerHTML``), so a test reads a chart as
// text. Elements that were given markup (``innerHTML = ...``) keep it as is.
// Every write to an element counts (a test can tell a frame that moved nothing).
export const stats = { writes: 0 };
const esc = (v) => String(v).replace(/&/g, "&amp;").replace(/</g, "&lt;");

export class FakeSvg {
  constructor(tag) {
    this.tag = tag;
    this.attrs = {};
    this.style = {};
    this.children = [];
    this.parentNode = null;
    this._text = "";
    this._html = null;
  }

  setAttribute(k, v) {
    stats.writes++;
    this.attrs[k] = String(v);
  }

  getAttribute(k) {
    return k in this.attrs ? this.attrs[k] : null;
  }

  removeAttribute(k) {
    stats.writes++;
    delete this.attrs[k];
  }

  appendChild(c) {
    stats.writes++;
    if (c.parentNode) c.parentNode.removeChild(c);
    c.parentNode = this;
    this.children.push(c);
    return c;
  }

  insertBefore(c, ref) {
    stats.writes++;
    if (c.parentNode) c.parentNode.removeChild(c);
    c.parentNode = this;
    const i = ref ? this.children.indexOf(ref) : -1;
    if (i >= 0) this.children.splice(i, 0, c);
    else this.children.push(c);
    return c;
  }

  removeChild(c) {
    const i = this.children.indexOf(c);
    if (i >= 0) this.children.splice(i, 1);
    c.parentNode = null;
    return c;
  }

  replaceChildren(...nodes) {
    stats.writes++;
    for (const c of this.children) c.parentNode = null;
    this.children = [];
    this._html = null;
    this._text = "";
    for (const n of nodes) this.appendChild(n);
  }

  get firstChild() {
    return this.children[0] || null;
  }

  set textContent(v) {
    this.replaceChildren();
    this._text = String(v);
  }

  get textContent() {
    return this._text;
  }

  set innerHTML(v) {
    this.replaceChildren();
    this._html = String(v);
  }

  get innerHTML() {
    return this._html !== null ? this._html : this.children.map(serialize).join("") + esc(this._text);
  }
}

export function serialize(node) {
  const attrs = Object.entries(node.attrs).map(([k, v]) => ` ${k}="${String(v).replace(/"/g, "&quot;")}"`).join("");
  return `<${node.tag}${attrs}>${node.innerHTML}</${node.tag}>`;
}

// Makes ``document.createElementNS`` give FakeSvg elements.
export function installFakeDom() {
  globalThis.document = { ...(globalThis.document || {}), createElementNS: (_ns, tag) => new FakeSvg(tag) };
}

// A chart box: a test element (``el``) that holds FakeSvg children and gives
// them back as markup in ``innerHTML``.
export function chartBox(el) {
  const holder = new FakeSvg("div");
  for (const k of ["children", "appendChild", "removeChild", "replaceChildren"]) {
    Object.defineProperty(el, k, { value: k === "children" ? undefined : holder[k].bind(holder), configurable: true, writable: true });
  }
  Object.defineProperty(el, "children", { get: () => holder.children, configurable: true });
  Object.defineProperty(el, "innerHTML", { get: () => holder.innerHTML, set: (v) => { holder.innerHTML = v; }, configurable: true });
  Object.defineProperty(el, "textContent", { get: () => holder.textContent, set: (v) => { holder.textContent = v; }, configurable: true });
  return el;
}
