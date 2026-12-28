// Index one history snapshot. Rebuild after a save or branch edit.
export function createBranches(messages, currentId) {
  const nodes = new Map(Object.entries(messages ?? {}).filter(([, m]) =>
    m && typeof m === 'object' && !Array.isArray(m)));
  const parent = new Map();
  for (const [id, m] of nodes) {
    parent.set(id, nodes.has(m.parentId) ? m.parentId : null);
  }

  // Promote the first repeated ancestor to a root in our index only. This
  // lets all three operations agree on broken trees without recursive walks.
  const checked = new Set();
  for (const id of nodes.keys()) {
    if (checked.has(id)) continue;
    const chain = new Set();
    let p = id;
    while (p !== null && !checked.has(p)) {
      if (chain.has(p)) {
        parent.set(p, null);
        break;
      }
      chain.add(p);
      p = parent.get(p);
    }
    for (const member of chain) checked.add(member);
  }

  const groups = new Map(), siblings = new Map(), lastChild = new Map();
  function add(p, id) {
    if (parent.get(id) !== p || siblings.has(id)) return;
    const role = nodes.get(id).role;
    if (!groups.has(p)) groups.set(p, new Map());
    const roles = groups.get(p);
    if (!roles.has(role)) roles.set(role, []);
    const ids = roles.get(role);
    ids.push(id);
    siblings.set(id, ids);
    if (p !== null) lastChild.set(p, id);
  }
  // Respect explicit order only for real children. Append unlisted children
  // in saved message order, which also defines the order of root alternatives.
  for (const [id, m] of nodes) {
    if (Array.isArray(m.childrenIds)) for (const child of m.childrenIds) add(id, child);
  }
  for (const [id, p] of parent) add(p, id);
  for (const roles of groups.values()) for (const ids of roles.values()) Object.freeze(ids);

  // Each node belongs to just one chain of last children. Walk those chains
  // once from their leaves so rendering sibling controls never scans a subtree.
  const leaves = new Map();
  for (const id of nodes.keys()) {
    if (lastChild.has(id)) continue;
    let p = id;
    while (true) {
      leaves.set(p, id);
      const up = parent.get(p);
      if (lastChild.get(up) !== p) break;
      p = up;
    }
  }

  return {
    path(id = currentId) {
      const list = [];
      while (nodes.has(id)) {
        list.push(nodes.get(id));
        id = parent.get(id);
      }
      return list.reverse();
    },
    alternatives(id = currentId) { return siblings.get(id) ?? []; },
    latest(id = currentId) { return leaves.get(id) ?? null; }
  };
}
