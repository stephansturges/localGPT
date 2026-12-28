import test from 'node:test';
import assert from 'node:assert/strict';
import {createBranches} from './branches.js';

function message(id, role, parentId, childrenIds) {
  return Object.freeze({id, role, parentId, childrenIds:Object.freeze(childrenIds)});
}

test('selected paths preserve message identity and branch choices stay independent', () => {
  const tree = Object.freeze({
    root:message('root', 'user', null, ['second', 'first']),
    edited:message('edited', 'user', null),
    intro:message('intro', 'system', null),
    first:message('first', 'assistant', 'root'),
    second:message('second', 'assistant', 'root'),
    follow:message('follow', 'user', 'first'),
    answer:message('answer', 'assistant', 'follow'),
    variant:message('variant', 'assistant', 'edited')
  });
  const b = createBranches(tree, 'second');
  assert.deepEqual(b.path(), [tree.root, tree.second]);
  assert.equal(b.path()[0], tree.root);
  assert.deepEqual(b.alternatives(), ['second', 'first']);
  assert.deepEqual(b.alternatives('root'), ['root', 'edited']);
  assert.deepEqual(b.alternatives('intro'), ['intro']);
  assert.equal(b.latest(), 'second');
  assert.equal(b.latest('root'), 'answer');
  assert.equal(b.latest('edited'), 'variant');
  assert.deepEqual(b.path('answer'), [tree.root, tree.first, tree.follow, tree.answer]);
});

test('stale, duplicate and foreign child IDs cannot override parent links', () => {
  const tree = {
    p:message('p', 'user', null, ['missing', 'b', 'foreign', 'b', 'a', 'note']),
    q:message('q', 'user', null, 'malformed'),
    a:message('a', 'assistant', 'p'),
    b:message('b', 'assistant', 'p'),
    c:message('c', 'assistant', 'p'),
    note:message('note', 'system', 'p'),
    foreign:message('foreign', 'assistant', 'q')
  };
  const b = createBranches(tree, 'p');
  assert.deepEqual(b.alternatives('a'), ['b', 'a', 'c']);
  assert.deepEqual(b.alternatives('note'), ['note']);
  assert.equal(b.latest(), 'c');
  assert.equal(b.latest('q'), 'foreign');
  assert.deepEqual(b.path('foreign'), [tree.q, tree.foreign]);
  assert.ok(Object.isFrozen(b.alternatives('a')));
});

test('broken parents and cycles yield finite, consistent paths', () => {
  const tree = {
    a:message('a', 'user', 'b', ['b']),
    b:message('b', 'assistant', 'a', ['a']),
    self:message('self', 'user', 'self', ['self']),
    orphan:message('orphan', 'user', 'missing'),
    invalid:null
  };
  const b = createBranches(tree, 'missing');
  assert.deepEqual(b.path(), []);
  assert.deepEqual(b.alternatives('invalid'), []);
  assert.equal(b.latest(), null);
  assert.equal(b.latest('a'), 'b');
  assert.deepEqual(b.path('b'), [tree.a, tree.b]);
  assert.deepEqual(b.path('orphan'), [tree.orphan]);
  assert.deepEqual(b.path('self'), [tree.self]);
  assert.equal(b.latest('self'), 'self');
  assert.deepEqual(createBranches(null).path(), []);
});

test('deep chains need no call stack and wide sibling groups share one index', () => {
  const nodes = Object.create(null);
  nodes.constructor = {id:'constructor', role:'user', parentId:null};
  let p = 'constructor';
  for (let i=0; i<20000; i++) {
    const id = 'node-' + i;
    nodes[id] = {id, role:i%2 ? 'user' : 'assistant', parentId:p};
    p = id;
  }
  for (let i=0; i<5000; i++) {
    const id = 'reply-' + i;
    nodes[id] = {id, role:'assistant', parentId:p};
  }
  const b = createBranches(nodes, p);
  assert.equal(b.path().length, 20001);
  assert.equal(b.latest('constructor'), 'reply-4999');
  assert.equal(b.alternatives('reply-0').length, 5000);
  assert.equal(b.alternatives('reply-0'), b.alternatives('reply-4999'));
});
