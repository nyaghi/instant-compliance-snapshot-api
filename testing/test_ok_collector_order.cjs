const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../deployment/ok-first-pass-ui.js'), 'utf8');
const schedule = vm.runInNewContext(source + '\ncollectOklahomaFirst');

test('preserves every collector and releases the other states together after Oklahoma', async () => {
  const states = ['TN', 'NV', 'NC', 'OK', 'NY'];
  const started = [];
  const releases = new Map();
  const collect = state => {
    started.push(state);
    return new Promise(resolve => releases.set(state, resolve));
  };
  const result = schedule(states, collect, null, () => {});
  assert.deepEqual(started, ['OK']);
  releases.get('OK')();
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(started, ['OK', 'TN', 'NV', 'NC', 'NY']);
  for (const release of releases.values()) release();
  await result;
});

test('a source failure releases the remaining states and cancellation prevents new work', async () => {
  const started = [];
  await assert.rejects(schedule(['NY', 'OK'], async state => {
    started.push(state);
    if (state === 'OK') throw Error('source unavailable');
  }, null, () => {}), /source unavailable/);
  assert.deepEqual(started, ['OK', 'NY']);
  const controller = new AbortController();
  started.length = 0;
  await schedule(['NY', 'OK'], async state => {
    started.push(state);
    controller.abort();
  }, controller.signal, () => {});
  assert.deepEqual(started, ['OK']);
});
