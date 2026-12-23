const assert = require('node:assert/strict');
const { spawn, spawnSync } = require('node:child_process');
const { once } = require('node:events');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const test = require('node:test');
const { command } = require('../bin/cli.cjs');
const env = { COGPU_WSL_DISTRO: 'Ubuntu', SystemRoot: 'C:\\Windows' };
const args = ['--', '-p', 'two words', '$(exit 13)', '中文 "$HOME" & ;', ''];

test('WSL receives literal arguments, project path and explicit distribution', () => {
  const cwd = 'D:\\work & files\\测试';
  const cmd = command(args, 'win32', env, cwd);
  assert.deepEqual(cmd.slice(0, 6), ['C:\\Windows\\System32\\wsl.exe',
    '--distribution', 'Ubuntu', '--exec', '/bin/bash', '-c']);
  assert.deepEqual(cmd.slice(7), ['cogpu', path.resolve(__dirname, '../bin/cogpu'), cwd, ...args]);
  assert.equal(command([], 'win32', {...env, COGPU_WSL_DISTRO: 'Ubuntu-24.04'}, cwd)[2], 'Ubuntu-24.04');
});

test('Unix keeps the Bash launcher', () => {
  assert.deepEqual(command(args, 'darwin'), ['/bin/bash', path.resolve(__dirname, '../bin/cogpu'), ...args]);
});

test('WSL bootstrap preserves cwd, argv and exit code', {skip: process.platform === 'win32'}, t => {
  const bootstrap = command([], 'win32', env, '/')[6];
  const shim = 'wslpath() { printf "%s" "$3"; }\n';
  // Node pipes can be sockets on Linux. Bash cannot reopen them via /dev/stdin.
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'cogpu launcher '));
  t.after(() => fs.rmSync(tmp, {recursive: true, force: true}));
  const script = path.join(tmp, 'fake launcher');
  fs.writeFileSync(script, 'printf "%s\\0" "$PWD" "$@"; exit 17');
  const run = dir => spawnSync('/bin/bash', ['-c', shim + bootstrap, 'cogpu',
    script, dir, ...args], {encoding: 'utf8'});
  const result = run(__dirname);
  assert.equal(result.status, 17, result.stderr);
  assert.deepEqual(result.stdout.split('\0'), [__dirname, ...args, '']);
  assert.notEqual(run('/does-not-exist/cogpu').status, 17);
});

test('Ctrl+C keeps the prompt until cleanup ends, and closing Node ends the launcher', {skip: process.platform === 'win32'}, async t => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'cogpu signals '));
  t.after(() => fs.rmSync(tmp, {recursive: true, force: true}));
  fs.copyFileSync(path.resolve(__dirname, '../bin/cli.cjs'), path.join(tmp, 'cli.cjs'));
  fs.writeFileSync(path.join(tmp, 'cogpu'), `
trap 'sleep .5; echo released; exit 130' INT
trap 'echo hangup; exit 9' HUP
trap 'echo terminated; exit 9' TERM
echo ready
while :; do sleep .1; done`);
  // A terminal sends Ctrl+C to the whole process group. A program signals only Node.
  for (const [signal, group, code, shown] of [['SIGINT', true, 130, 'released'],
                                              ['SIGHUP', false, 9, 'hangup'], ['SIGTERM', false, 9, 'terminated']]) {
    const child = spawn(process.execPath, [path.join(tmp, 'cli.cjs')], {detached: true, stdio: ['ignore', 'pipe', 'inherit']});
    let out = '';
    child.stdout.on('data', data => { out += data; });
    const closed = once(child, 'close');
    try {
      await once(child.stdout, 'data');
      process.kill(group ? -child.pid : child.pid, signal);
      const [status] = await once(child, 'exit');
      assert.equal(status, code, signal);
      await closed;
      assert.equal(out, `ready\n${shown}\n`);
    } finally {
      try { process.kill(-child.pid, 'SIGKILL'); } catch {}
    }
  }
});

test('Windows help and version work without a distribution', {skip: process.platform !== 'win32'}, () => {
  for (const [flag, expected] of [['--version', 'cogpu ' + require('../package.json').version],
                                  ['-h', '--atomic'], ['--help', '--safe'], ['--gpu', '--gpu L4']]) {
    const result = spawnSync(process.execPath, [require.resolve('../bin/cli.cjs'), flag], {
      env: {...process.env, COGPU_WSL_DISTRO: 'no-such-cogpu-test-distro'}, encoding: 'utf8',
    });
    assert.equal(result.status, 0, result.stderr);
    assert.ok(result.stdout.includes(expected), result.stdout);
  }
});

test('select Ubuntu-24.04 when Ubuntu is absent, without picking Docker', () => {
  const select = (names, encoding) => command([], 'win32', {SystemRoot: env.SystemRoot}, 'C:\\',
    () => ({stdout: Buffer.from(names, encoding)}))[2];
  assert.equal(select('docker-desktop\r\nUbuntu-24.04\r\n', 'utf16le'), 'Ubuntu-24.04');
  assert.equal(select('Ubuntu-24.04\nUbuntu\n', 'utf8'), 'Ubuntu');
  assert.equal(select('docker-desktop\n', 'utf8'), 'Ubuntu');
});
