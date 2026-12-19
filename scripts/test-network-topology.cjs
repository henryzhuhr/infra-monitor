// Run the generated chart against synthetic Prometheus frames.
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const path = require('node:path');
const json = execFileSync('ruby', [path.join(__dirname, 'render-topology.rb'),
  path.join(__dirname, '../examples/network')]);
const panel = JSON.parse(json).panels.find(p => p.id === 1);
const render = new Function('context', 'matchMedia', panel.options.getOption);
const chart = {off() {}, on() {}};
function inspect(status, reduced = false) {
  const series = panel.targets.map(({refId}) => ({
    refId, fields: [{type: 'number', values: [refId === 'Q0' ? status : 1]}]
  }));
  const option = render({panel: {chart, data: {series}}}, () => ({matches: reduced}));
  return option.series[0].renderItem({}, {getWidth: () => 300, getHeight: () => 620}).children;
}
for (const [status, color] of [[0, '#ff6378'], [-1, '#8995a5'], [null, '#8995a5']]) {
  const items = inspect(status);
  assert(items.some(el => el.type === 'polyline'));
  assert(items.filter(el => el.type === 'polyline').every(el => el.style.stroke === color && el.style.lineDash));
  assert(!items.some(el => el.keyframeAnimation));
}
for (const type of ['circle', 'polyline'])
  assert(inspect(1).some(el => el.type === type && el.keyframeAnimation));
assert(!inspect(1, true).some(el => el.keyframeAnimation));
