#!/usr/bin/env node
const { spawn, spawnSync } = require('node:child_process');
const { once } = require('node:events');
const { existsSync, readFileSync } = require('node:fs');
const path = require('node:path');

const launcher = path.join(__dirname, 'cogpu');
// Pass paths and prompts as positional parameters, never as shell source.
// Refuse to start Claude in a fallback directory if a drive isn't mounted.
const bootstrap = [
  'set -eu',
  'export PATH="$HOME/.local/bin:$PATH"',
  'script=$(wslpath -a -u "$1")',
  'project=$(wslpath -a -u "$2")',
  'shift 2',
  'cd -- "$project"',
  'exec /bin/bash "$script" "$@"',
].join('\n');

function chooseDistro(output) {
  // wsl --list --quiet may return UTF-16LE even when the console uses UTF-8.
  const names = output.toString(output.includes(0) ? 'utf16le' : 'utf8')
    .split(/\r?\n/).map(name => name.trim());
  return names.includes('Ubuntu') ? 'Ubuntu' :
    names.includes('Ubuntu-24.04') ? 'Ubuntu-24.04' : 'Ubuntu';
}

function command(args, platform, env, cwd, run = spawnSync) {
  if (platform !== 'win32') return ['/bin/bash', launcher, ...args];
  const exe = path.win32.join(env.SystemRoot, 'System32', 'wsl.exe');
  const distro = env.COGPU_WSL_DISTRO ||
    chooseDistro(run(exe, ['--list', '--quiet'], {timeout: 5000}).stdout || Buffer.alloc(0));
  return [exe,
    '--distribution', distro, '--exec', '/bin/bash', '-c', bootstrap,
    'cogpu', launcher, cwd, ...args];
}

function nativeCommand(args, env, run = spawnSync) {
  const scripts = path.win32.join(env.USERPROFILE, 'AppData', 'Local', 'cogpu', 'venv', 'Scripts');
  const bundled = path.win32.join(scripts, 'python.exe');
  const candidates = env.COGPU_PYTHON ? [[env.COGPU_PYTHON]] :
    [...(existsSync(bundled) ? [[bundled]] : []), ['py.exe', '-3'], ['python.exe']];
  for (const [exe, ...prefix] of candidates) {
    const check = run(exe, [...prefix, '-c', 'import sys;sys.exit(sys.version_info < (3, 10))'],
      { stdio: 'ignore', timeout: 5000, shell: false });
    if (check.status === 0) {
      if (existsSync(bundled)) env.PATH = scripts + ';' + env.PATH;
      env.PYTHONUTF8 = '1';
      env.NoDefaultCurrentDirectoryInExePath = '1';
      return [exe, ...prefix, '-B', '-X', 'utf8', path.join(__dirname, '../lib/windows.py'), ...args];
    }
  }
  throw new Error('Python 3.10+ required. Install Python 3.13 (winget install Python.Python.3.13), ' +
    'then restart PowerShell and run cogpu setup. Colab CLI needs Python 3.12+.');
}

async function main(args) {
  const windows = process.platform === 'win32';
  if (windows && args.length === 1) {
    const flag = args[0];
    if (flag === '--version') {
      console.log('cogpu ' + require('../package.json').version);
      return 0;
    }
    if (['--help', '-h', '--gpu', '--gpu='].includes(flag)) {
      const file = flag.startsWith('--gpu') ? 'gpu.txt' : 'help.txt';
      process.stdout.write(readFileSync(path.join(__dirname, file), 'utf8'));
      if (!flag.startsWith('--gpu')) {
        console.log('Windows: cogpu setup installs missing CLIs with confirmation. Use cogpu login for Google.');
      }
      return 0;
    }
  }
  const wsl = windows && (process.env.COGPU_WINDOWS_BACKEND === 'wsl' ||
    (!process.env.COGPU_WINDOWS_BACKEND && process.env.COGPU_WSL_DISTRO));
  let invocation;
  try {
    invocation = windows && !wsl ? nativeCommand(args, process.env) :
      command(args, process.platform, process.env, process.cwd());
  } catch (error) {
    console.error('cogpu:', error.message);
    return 1;
  }
  const [exe, ...argv] = invocation;
  let child, status, signal, failure;
  // Ctrl+C reaches the launcher too. Stay until it has released the GPU.
  process.on('SIGINT', () => {});
  // A closed terminal or another program may signal only this process.
  // On Windows, kill() would end the launcher before it can clean up.
  if (!windows) for (const name of ['SIGHUP', 'SIGTERM']) process.on(name, () => child.kill(name));
  try {
    child = spawn(exe, argv, { stdio: 'inherit', shell: false });
    [status, signal] = await once(child, 'exit');
  } catch (error) {
    failure = error;
    console.error('cogpu:', error.message);
  }
  if (wsl && (failure || status === 0xffffffff || status === -1)) {
    console.error('cogpu: Check wsl.exe -l -v. Install Ubuntu or set COGPU_WSL_DISTRO.');
  }
  if (windows && status === 0xffffffff) return 1;
  return status ?? (signal === 'SIGINT' ? 130 : 1);
}

if (require.main === module) main(process.argv.slice(2)).then(code => { process.exitCode = code; });
module.exports = { command, nativeCommand };
