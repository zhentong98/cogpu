#!/bin/bash
set -eu
main="$(cd "$(dirname "$0")" && pwd -P)/bin/cogpu"
test -x "$main" || { echo "找不到可执行文件 $main" >&2; exit 1; }
for module in agents cli owner chats doctor drive metrics models monitor preferences progress runtimes ssh_bridge ssh_recovery web words; do
  test -r "$(dirname "$main")/../lib/$module.py" || { echo "缺少 lib/$module.py，请使用完整仓库" >&2; exit 1; }
done
test -r "$(dirname "$main")/../lib/web.html" || { echo "缺少 lib/web.html，请使用完整仓库" >&2; exit 1; }
for rpc in launch poll resume idle; do
  test -r "$(dirname "$main")/../lib/remote/$rpc.py" || { echo "Missing remote script: $rpc" >&2; exit 1; }
done
mkdir -p "$HOME/bin" "$HOME/.local/share/cogpu"
stub="$HOME/.local/share/cogpu/launch"
link="$HOME/bin/cogpu"
if [[ -e "$link" || -L "$link" ]]; then
  [[ "$(readlink "$link")" == "$stub" ]] || { echo "$link 已存在，安装中止" >&2; exit 1; }
fi
{
  echo '#!/bin/bash'
  printf 'main=%q\n' "$main"
  cat <<'STUB'
[[ -x "$main" ]] || { echo "Cannot find $main. Reconnect the drive or rerun install.sh." >&2; exit 1; }
exec "$main" "$@"
STUB
} > "$stub"
chmod 755 "$stub"
[[ -L "$link" ]] || ln -s "$stub" "$link"
rc="${ZDOTDIR:-$HOME}/.zshrc"
if [[ ${SHELL:-} == */bash ]]; then rc="$HOME/.bashrc"; fi
line='case ":$PATH:" in *":$HOME/bin:"*) ;; *) export PATH="$HOME/bin:$PATH" ;; esac # cogpu'
grep -Fqx "$line" "$rc" 2>/dev/null || printf '\n%s\n' "$line" >> "$rc"
echo 'Installed. Open a new terminal or run export PATH="$HOME/bin:$PATH"'
