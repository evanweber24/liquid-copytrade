/* Liquid Graph Float: gently bobs each node in Obsidian's built-in graph view.
   Uses unofficial internals (view.renderer.nodes / renderer.changed()). If an
   Obsidian update changes those, this plugin just stops doing anything. */
const { Plugin } = require("obsidian");

const AMPLITUDE = 6;      // how far a node drifts (graph units)
const SPEED = 0.0009;     // how fast it drifts

module.exports = class LiquidGraphFloat extends Plugin {
  onload() {
    this.enabled = true;
    this.offsets = new WeakMap();
    this.phases = new Map();
    this.addCommand({
      id: "toggle-float",
      name: "Toggle floating nodes",
      callback: () => { this.enabled = !this.enabled; if (!this.enabled) this.resetAll(); },
    });
    const loop = (t) => {
      this.frame = window.requestAnimationFrame(loop);
      if (!this.enabled || document.hidden) return;
      try { this.tick(t); } catch (e) { /* internals changed; stay quiet */ }
    };
    this.frame = window.requestAnimationFrame(loop);
  }

  onunload() {
    if (this.frame) window.cancelAnimationFrame(this.frame);
    this.resetAll();
  }

  renderers() {
    const out = [];
    for (const type of ["graph", "localgraph"]) {
      for (const leaf of this.app.workspace.getLeavesOfType(type)) {
        const r = leaf.view && leaf.view.renderer;
        if (r && Array.isArray(r.nodes)) out.push(r);
      }
    }
    return out;
  }

  phase(id) {
    let p = this.phases.get(id);
    if (!p) {
      let h = 0;
      for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) | 0;
      const a = ((h >>> 0) % 1000) / 1000 * Math.PI * 2;
      const b = ((h >>> 10) % 1000) / 1000 * Math.PI * 2;
      const s = 0.7 + ((h >>> 20) % 600) / 1000;
      p = { a, b, s };
      this.phases.set(id, p);
    }
    return p;
  }

  tick(t) {
    for (const r of this.renderers()) {
      const dragging = r.dragNode || null;
      for (const node of r.nodes) {
        if (typeof node.x !== "number" || typeof node.y !== "number") continue;
        const prev = this.offsets.get(node) || { dx: 0, dy: 0 };
        if (node === dragging) { this.offsets.set(node, { dx: 0, dy: 0 }); continue; }
        const p = this.phase(String(node.id));
        const w = t * SPEED * p.s;
        const dx = AMPLITUDE * Math.sin(w + p.a);
        const dy = AMPLITUDE * Math.cos(w * 1.3 + p.b);
        node.x += dx - prev.dx;
        node.y += dy - prev.dy;
        this.offsets.set(node, { dx, dy });
      }
      if (typeof r.changed === "function") r.changed();
    }
  }

  resetAll() {
    try {
      for (const r of this.renderers()) {
        for (const node of r.nodes) {
          const o = this.offsets.get(node);
          if (o) { node.x -= o.dx; node.y -= o.dy; this.offsets.delete(node); }
        }
        if (typeof r.changed === "function") r.changed();
      }
    } catch (e) {}
  }
};
