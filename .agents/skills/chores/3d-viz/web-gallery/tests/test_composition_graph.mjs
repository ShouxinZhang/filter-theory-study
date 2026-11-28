import assert from 'node:assert/strict';
import test from 'node:test';
import { CompositionGraph } from '../assets/templates/gallery-x-dark/src/gallery/composition_graph.js';
import {
  CompositionGraph as KitCompositionGraph,
  registerPreviewFx,
  listPreviewFx,
  runPreviewFx,
} from '../assets/templates/kits/composition/index.js';

const root = { id: 'house', label: '公寓', children: [
  { ref: 'flat', slot: '3F', label: '三楼' },
  { ref: 'flat', slot: '4F', label: '四楼' }
] };
const flat = { id: 'flat', label: '户型', children: [
  { ref: 'seat', slot: 'east', label: '东侧' },
  { ref: 'seat', slot: 'west', label: '西侧' }
] };
const seat = { id: 'seat', label: '沙发' };
const graph = nodes => new CompositionGraph({version: 1, root: root.id, nodes});

test('instance paths preserve both levels of repeated placements', () => {
  const g = graph([root, flat, seat]);
  assert.equal(g.counts.get('seat'), 4n);
  assert.deepEqual([...g.paths('seat')].map(p => p.map(e => e.slot)), [
    ['3F','east'], ['4F','east'], ['3F','west'], ['4F','west']
  ]);
  assert.equal(g.search('沙发')[0], seat);
  assert.equal(g.search('SEAT')[0], seat);
  assert.equal(g.search('缺件').length, 0);
});

test('invalid graphs fail before position indexing or navigation', () => {
  assert.throws(() => graph([root]), /找不到部件/);
  assert.throws(() => graph([root, flat, seat, seat]), /重复/);
  assert.throws(() => graph([root, flat, { ...seat, children: [{ref:'flat',slot:'loop'}] }]), /循环/);
  assert.throws(() => graph([root, flat, seat, {id:'other',label:'孤立部件'}]), /没有装配路径/);
});

test('kit-composition provides equivalent DAG and pluggable preview FX registry', () => {
  const g = new KitCompositionGraph({ version: 1, root: root.id, nodes: [root, flat, seat] });
  assert.equal(g.counts.get('seat'), 4n);

  let started = 0;
  let stopped = 0;
  const unregister = registerPreviewFx('demo-fx', () => {
    started += 1;
    return () => {
      stopped += 1;
    };
  });
  assert.ok(listPreviewFx().includes('demo-fx'));
  const stop = runPreviewFx(['demo-fx', 'non-existent-fx'], {}, {});
  assert.equal(started, 1);
  assert.equal(stopped, 0);
  stop();
  stop(); // idempotent cleanup
  assert.equal(stopped, 1);
  unregister();
  assert.ok(!listPreviewFx().includes('demo-fx'));
});
