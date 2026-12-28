import test from 'node:test';
import assert from 'node:assert/strict';
import {citationLinks, receiveSources} from './citations.js';

const first = 'https://one.test/doc?version=1&lang=en';
const second = 'https://two.test/article';
function source(id, metadata = [{}], document = ['excerpt']) {
  return {source: {id}, document, metadata};
}

test('live sources and citations retain the same one-based positions as reloaded messages', () => {
  const message = {};
  const files = [source('file-id'), source(null)];
  receiveSources(message, 'chat:completion', {sources: files});
  receiveSources(message, 'source', source(first));
  receiveSources(message, 'citation', source(first));
  receiveSources(message, 'response:completion', {sources: [], done: true});
  receiveSources(message, 'status', {sources: [source(second)]});
  assert.equal(files.length, 2);
  assert.deepEqual(citationLinks(message.sources), [null, null, first]);
  assert.deepEqual(citationLinks(JSON.parse(JSON.stringify(message)).sources), [null, null, first]);
});

test('numbering follows metadata identities and shorter document/metadata arrays', () => {
  const catalog = [
    source('unused', [{source: first}, {source: second}], ['one']),
    source('unused', [{source: first}, {}], ['two', 'file']),
    source(second, [], ['none']),
    source(second, [{url: second}], ['read', 'no metadata'])
  ];
  assert.deepEqual(citationLinks(catalog), [first, null, second]);
});

test('unsafe destinations and conflicting metadata occupy their slots without a link', () => {
  const unsafe = ['javascript:alert(1)', '//one.test', '/local', 'http://one.test:99999/',
    'https://one.test\\path/', 'data:text/html,test', 'https://one.test/ bad', 'https://',
    'https://one.test/\n', 'ftp://one.test/', 'https:///one.test'];
  const catalog = [...unsafe.map(id => source(id)), source(first), source(first, [{url: second}]), source(second)];
  assert.deepEqual(citationLinks(catalog), [...Array(unsafe.length + 1).fill(null), second]);
  assert.deepEqual(citationLinks(null), []);
  assert.deepEqual(citationLinks([null, {}, source('ignored', null)]), []);
});
