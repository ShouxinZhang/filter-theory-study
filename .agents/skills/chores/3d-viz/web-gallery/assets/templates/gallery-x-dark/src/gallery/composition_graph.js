// Keep one entry per prototype. An edge describes a single placed instance.
export class CompositionGraph {
  constructor(data) {
    if (data.version !== 1 || !Array.isArray(data.nodes)) throw new Error('不支持的依赖清单格式');
    this.root = data.root;
    this.nodes = new Map();
    this.parents = new Map();
    for (const node of data.nodes) {
      if (this.nodes.has(node.id)) throw new Error(`重复的部件 ID：${node.id}`);
      this.nodes.set(node.id, node);
      this.parents.set(node.id, []);
    }
    if (!this.nodes.has(this.root)) throw new Error('找不到根装配');
    for (const node of data.nodes) {
      for (const edge of node.children || []) {
        const incoming = this.parents.get(edge.ref);
        if (!incoming) throw new Error(`找不到部件 ${edge.ref}`);
        incoming.push({ parent: node.id, edge });
      }
    }
    this.counts = new Map();
    const visiting = new Set();
    const count = id => {
      if (this.counts.has(id)) return this.counts.get(id);
      if (visiting.has(id)) throw new Error('部件引用形成循环');
      visiting.add(id);
      const parents = this.parents.get(id);
      let n = id === this.root ? 1n : 0n;
      for (const {parent} of parents) n += count(parent);
      visiting.delete(id);
      this.counts.set(id, n);
      return n;
    };
    for (const id of this.nodes.keys()) {
      if (!count(id)) throw new Error(`部件没有装配路径：${id}`);
    }
  }

  // Enumerate actual instance paths lazily, including shared subassemblies.
  *paths(id) {
    if (id === this.root) {
      yield [];
      return;
    }
    for (const {parent, edge} of this.parents.get(id)) {
      for (const prefix of this.paths(parent)) yield [...prefix, edge];
    }
  }

  search(query) {
    const words = query.toLocaleLowerCase().trim().split(/\s+/);
    return [...this.nodes.values()].filter(node => {
      const text = (node.label + ' ' + node.id).toLocaleLowerCase();
      return words.every(word => text.includes(word));
    });
  }
}
