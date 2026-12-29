"""The one language cogpu speaks, in the terminal and on the control page."""
import contextlib
import os
from pathlib import Path
import re
import sys

FILE = Path.home()/".local/share/cogpu/language"
LANGUAGES = ("zh", "en")


def system():
    """The language of this computer: Chinese or, for everyone else, English."""
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(name, "").split(".")[0]
        if value not in ("", "C", "POSIX"):
            return "zh" if value.lower().startswith("zh") else "en"
    if os.name == "nt":
        import ctypes
        return "zh" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3ff == 4 else "en"
    return "en"


def saved():
    try:
        value = FILE.read_text(encoding="utf8").strip()
    except (OSError, ValueError):
        return None
    return value if value in LANGUAGES else None


def chosen():
    """What the user reads."""
    return saved() or system()


def language():
    forced = os.environ.get("COGPU_LANGUAGE")  # The control page reads the Chinese text of its GPU owner.
    return forced if forced in LANGUAGES else chosen()


def save(value):
    if value not in LANGUAGES:
        raise ValueError(say("语言只能选 zh 或 en。", "Language must be zh or en."))
    FILE.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    FILE.write_text(value+"\n", encoding="utf8")


def say(chinese, english):
    return chinese if language() == "zh" else english


def agree(question):
    """Ask before anything is installed. Only a clear yes counts."""
    print(question+" [y/N] ", end="", file=sys.stderr, flush=True)
    return sys.stdin.readline().strip().lower() in ("y", "yes", "是")


def tell(text):
    if language() == "zh":
        return text
    codes = re.match(r"(?:\r|\x1b\[[0-9;?]*[A-Za-z])*", text)[0]  # They redraw a terminal line.
    return codes+english(text[len(codes):])


class Spoken:
    """A terminal stream that shows every message in the one language."""

    def __init__(self, stream):
        self.stream = stream

    def __getattr__(self, name):
        return getattr(self.stream, name)

    def write(self, text):
        self.stream.write("\n".join(map(tell, text.split("\n"))))
        return len(text)


@contextlib.contextmanager
def spoken():
    before = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = map(Spoken, before)
    try:
        yield
    except SystemExit as exc:  # Python would print its text after the streams are back.
        if not isinstance(exc.code, str):
            raise
        print(exc.code, file=sys.stderr)
        raise SystemExit(1) from None
    finally:
        sys.stdout, sys.stderr = before


# cogpu writes its messages in Chinese, and this is the English for each. {} stands for a value, which is
# translated too. The first match counts. tests/test_words.py fails when a message has no translation.
MESSAGES = (
    ('{} 请用 cogpu status 核对是否有显卡正在计费。', '{0} Run cogpu status to see whether a GPU is billing.'),
    ('这一步出了问题：{}', 'Something went wrong on the GPU: {0}'),
    # chats
    ('正在核对现有显卡…', 'Checking which GPUs are on…'),
    ('保留已有显卡，单独申请 {}。多台机器会分别计费。',
     'Keeping the GPU that is already on and requesting a separate {0}. Each GPU bills separately.'),
    ('上一个窗口仍在断开连接，请几秒后重试。', 'The previous window is still disconnecting. Try again in a few seconds.'),
    ('上一个请求正在退出，等待完成后重新核对显卡。Ctrl+C 取消等待。',
     'The previous request is still ending. cogpu checks again when it is done. Press Ctrl+C to stop waiting.'),
    ('上一个请求正在退出，等待完成后重新核对显卡', 'The previous request is still ending'),
    ('旧请求尚未结束，已停止等待。请运行 cogpu status。',
     'The previous request has not ended, so cogpu stopped waiting. Run cogpu status.'),
    ('正在和另一个窗口一起等 {} · {}，不会重复申请。',
     'Another window is already waiting for {0} · {1}. Waiting with it, without a second request.'),
    ('原窗口还在选卡，无法保证拿到 {}。没有另开申请，请查看原窗口。',
     'Another window is still choosing a GPU, so {0} is not certain. Nothing was requested here. Check that window.'),
    ('原窗口还在选卡，等它确定型号后再试。未重复申请。',
     'Another window is still choosing a GPU. Wait until it has one, then try again. Nothing was requested here.'),
    ('其他窗口正在使用 {}。请加上 {} 再运行一次来加入，原窗口不受影响。',
     'Another window is using {0}. To join it, run the command again with {1}. That window is not affected.'),
    ('当前已有 {}，没有申请 {}。原窗口不受影响。请等原会话释放后再试。',
     '{0} is already on, so no {1} was requested. The other window is not affected. Try again when that GPU is off.'),
    ('无法核对原窗口的连接。请先退出旧窗口。', 'Could not check the connection of the other window. Close that window first.'),
    ('无法核对当前模型，请检查原窗口。', 'Could not check which model is running. Look at the other window.'),
    ('无法启动共享服务。', 'Could not start the process that manages the GPU.'),
    ('无法验证共享连接。', 'Could not verify the connection to the GPU.'),
    ('连接服务没有正常结束，请用 cogpu --status 检查。',
     'The process that manages the GPU did not end properly. Run cogpu --status to check.'),
    ('连接服务没有正常结束。', 'The process that manages the GPU did not end properly.'),
    ('已连接 {}，正在打开 {}。', 'Connected to {0}. Opening {1}.'),
    ('已连接 {}', 'Connected to {0}'),
    ('要继续用请运行 cogpu {}，要立即关机请运行 cogpu --stop --gpu {}。',
     'To use it again, run cogpu {0}. To turn it off now, run cogpu --stop --gpu {1}.'),
    ('当前聊天上下文 {} token，单次输出上限 {}。', 'This chat has a context of {0} tokens. One answer can have up to {1}.'),
    ('请求 {}K，当前服务可用 {}K。本窗口按实际容量运行。如需扩容，请先正常退出这张卡的所有聊天，再在保留期内用相同命令重连。',
     'You asked for {0}K, and {1}K is available. This window uses what is available. To get more, leave every chat on this GPU, then run the same command again while the GPU is still on.'),
    ('本次聊天用时 {} 秒', 'This chat took {0} seconds'),
    ('Google 已经收回这台机器，聊天断开了。需要时请重新申请显卡。',
     'Google took this machine back and the chat was cut off. Request a GPU again when you need one.'),
    ('显卡的身份校验失败，聊天断开了，并已关机。', 'The identity check of the GPU failed. The chat was cut off and the GPU turned off.'),
    ('原窗口已退出，请在这里完成 Google 云盘授权。', 'The other window is closed. Allow access to Google Drive here.'),
    ('这次没连上，正在检查云盘。', 'That did not connect. Checking Google Drive.'),
    ('还有 {} 个聊天窗口，继续保留显卡和 SSH。', 'Chat windows still open: {0}. The GPU stays on.'),
    ('还有 {} 个窗口在等显卡，会继续申请。', 'Windows still waiting for a GPU: {0}. cogpu goes on asking.'),
    ('正在取消，请稍等。如果 Colab 还在处理申请，要等它返回结果。不要重复按 Ctrl+C。',
     'Cancelling. If Colab is still working on the request, this waits for its answer. Do not press Ctrl+C again.'),
    # cli
    ('{} 要紧跟在 cogpu 后面。没有申请显卡。要原样传给聊天工具，请写在 -- 后面。',
     '{0} must come right after cogpu. No GPU was requested. To pass it to the chat tool, put it after --.'),
    ('无法识别 {}，是不是要用 {}？没有申请显卡。要原样传给聊天工具，请写在 -- 后面。',
     'Unknown option {0}. Did you mean {1}? No GPU was requested. To pass it to the chat tool, put it after --.'),
    ('T4 装不下 Qwen4。去掉模型选项会用 gpt-oss 20B，也可以用 --model 选一个更小的模型。',
     'A T4 cannot hold Qwen4. Leave out the model option to use gpt-oss 20B, or choose a smaller model with --model.'),
    ('不支持的 GPU {}', 'Unsupported GPU {0}'),
    ('默认使用 vLLM，AtomicChat 请用 --atomic', 'vLLM is the default. For AtomicChat, use --atomic'),
    ('--all 只能用于 cogpu --stop --all', '--all works only as cogpu --stop --all'),
    ('请使用 cogpu --monitor --once', 'Use cogpu --monitor --once'),
    ('--normal、--atomic 和 --model 只能选一个模型', 'Choose only one of --normal, --atomic and --model'),
    ('请用 cogpu --{} --gpu {}', 'Use cogpu --{0} --gpu {1}'),
    ('请勿同时使用管理命令和聊天选项', 'Chat options do not work with --status, --stop or --monitor'),
    ('--wait 请输入 1 到 999999 之间的整数分钟', '--wait takes whole minutes from 1 to 999999'),
    ('--context 支持 auto、64k、128k、192k、256k', '--context takes auto, 64k, 128k, 192k or 256k'),
    ('超过 64K 只支持 A100 的 AtomicChat', 'More than 64K works only with AtomicChat on an A100'),
    ('请勿同时指定 {} 权限参数和 --safe 或 --bypass', 'Do not combine permission options of {0} with --safe or --bypass'),
    ('{} 有 {} GB，{} 装不下。请换一个更小的版本。', '{0} is {1} GB and does not fit on {2}. Choose a smaller version.'),
    ('{} 未经测试，可能无法正常聊天或改文件。下载 {} GB。', '{0} is untested and may not chat or edit files properly. Download: {1} GB.'),
    ('{} 下载 {} GB。', '{0}. Download: {1} GB.'),
    ('[{}] 等待分配或正在退出', '[{0}] waiting for a GPU or shutting down'),
    ('云盘上次更新（{}）：{}', 'Google Drive, last update {0}: {1}'),
    ('没有 {} 在运行。开着的是 {}。', 'No {0} is running. What is on: {1}.'),
    ('没有 cogpu 的显卡在运行。', 'No cogpu GPU is running.'),
    ('账号里还有一张不是 cogpu 管理的 {}，可能正在计费。要关掉它请运行 colab stop -s {}。',
     'Your account also has a GPU ({0}) that cogpu does not manage. It may be billing. To turn it off, run colab stop -s {1}.'),
    ('显卡型号已变化，跳过 {}', 'The GPU model has changed. Skipped {0}'),
    ('正在停止 {}', 'Stopping {0}'),
    ('联系不上 Colab，没有确认关机，显卡可能还在计费。网络恢复后请再运行一次 cogpu --stop。',
     'Could not reach Colab, so the GPU is not confirmed off and may still be billing. Run cogpu --stop again when the network is back.'),
    ('查询计算单位失败。请检查网络和登录，运行 colab usage 自行授权。',
     'Could not read your compute units. Check your network, then run cogpu login.'),
    ('查询计算单位失败。请检查网络，运行 cogpu login 核对登录。',
     'Could not read your compute units. Check your network, then run cogpu login to check your sign-in.'),
    ('配置命令无效，请运行 cogpu config --help', 'Unknown settings command. Run cogpu config --help'),
    ('已取消，未保存。', 'Cancelled. Nothing was saved.'),
    ('请单独运行 setup 或 login', 'Run setup or login on its own'),
    ('请运行 cogpu check 作者/模型，例如 cogpu check {}', 'Run cogpu check OWNER/NAME, for example cogpu check {0}'),
    ('cogpu web 只支持 --gpu、--model、--atomic、--normal、--wait、--drive、--safe 和 --bypass',
     'cogpu web takes only --gpu, --model, --atomic, --normal, --wait, --drive, --safe and --bypass'),
    ('未知命令。请用 cogpu status 查看状态，或用 cogpu --help 查看帮助。传入提示词请用 cogpu -- 提示词（可能计费）。',
     'Unknown command. Use cogpu status to see what is on, or cogpu --help. To pass a prompt, use cogpu -- PROMPT, which may bill.'),
    ('请单独运行 cogpu settings 或 cogpu config', 'Run cogpu settings or cogpu config on its own'),
    ('{} 后面要跟一个值', '{0} needs a value'),
    ('{} 不能和 {} 一起用', '{0} does not work together with {1}'),
    # drive
    ('如果没有自动打开浏览器，请打开这个链接：', 'If your browser did not open, open this link:'),
    ('【需要你操作】请在浏览器点「允许」，然后回到这里按一次回车（Enter）。',
     'YOUR TURN: click Allow in the browser, then come back here and press Enter once.'),
    ('已获得授权，正在打开你的云盘。', 'Access allowed. Opening your Google Drive.'),
    ('云盘没有连上。将自动检查并重试一次。', 'Google Drive did not connect. cogpu checks and tries once more.'),
    ('Google 云盘已连接。', 'Google Drive is connected.'),
    ('{}，{} GB，已有 {} 秒没有收到数据', '{0}, {1} GB, no data for {2} seconds'),
    # models
    ('原版 Qwen4 · vLLM', 'Qwen4 · vLLM'),
    ('{} · 未测试', '{0} · untested'),
    ('没有 {} 这个版本，可选：{}。写法：{}', 'There is no version {0}. Choose from {1}. Write it as {2}'),
    ('请选一个版本，可选：{}。写法：{}', 'Choose a version: {0}. Write it as {1}'),
    ('模型名称要写成 作者/模型 或 作者/模型:版本，例如 {}。', 'Write the model as OWNER/NAME or OWNER/NAME:VERSION, for example {0}.'),
    ('{} 要先登录并同意条款才能下载，cogpu 不会使用你的 Hugging Face 账号。请换一个公开版本。',
     '{0} needs a sign-in and accepted terms. cogpu does not use your Hugging Face account. Choose a public version.'),
    ('{} 的文件不齐，请换一个版本。', '{0} has missing files. Choose another version.'),
    ('Hugging Face 暂时无法查询（{}），请稍后再试。', 'Hugging Face does not answer right now ({0}). Try again later.'),
    ('连不上 Hugging Face，请检查网络。', 'Could not reach Hugging Face. Check your network.'),
    ('在 Hugging Face 找不到这个公开模型，请核对名称。', 'Hugging Face has no public model with this name. Check the name.'),
    ('{} 不是 GGUF 格式，暂时不能用。请在 Hugging Face 找它的 GGUF 版本。',
     '{0} is not in GGUF format, which cogpu needs. Look for a GGUF version on Hugging Face.'),
    ('{} 不是 GGUF 格式，暂时不能用。可以改用：{}', '{0} is not in GGUF format, which cogpu needs. You can use: {1}'),
    ('{} 不是 GGUF 格式，暂时不能用。', '{0} is not in GGUF format, which cogpu needs.'),
    ('可以改用：{}', 'You can use: {0}'),
    ('请在 Hugging Face 找它的 GGUF 版本。', 'Look for a GGUF version on Hugging Face.'),
    ('{} 的文件名含有不支持的字符。', 'A file name of {0} has characters that cogpu does not support.'),
    ('{} 没有提供文件校验值，无法确认下载是否完整。', '{0} has no checksums, so cogpu could not tell whether a download is complete.'),
    ('{} 最多只支持 {}K 上下文，写代码至少需要 64K。', '{0} supports a context of at most {1}K. Coding needs at least 64K.'),
    ('查不到 {} 的上下文长度，无法确认能不能用。', 'The context length of {0} is unknown, so cogpu cannot tell whether it works.'),
    ('模型', 'Model'),
    ('下载', 'Download'),
    ('{} GB，可以看图', '{0} GB, can see images'),
    ('{} GB，只支持文字', '{0} GB, text only'),
    ('可以看图', 'can see images'),
    ('只支持文字', 'text only'),
    ('{}（估算）', '{0} (estimate)'),
    ('装得下', 'fits'),
    ('偏紧，可能较慢', 'is tight and may be slow'),
    ('装不下', 'is too small'),
    ('状态', 'Status'),
    ('已在 Colab 显卡上试过聊天和改文件。', 'Chat and file editing worked on a Colab GPU.'),
    ('未测试。这里只核对格式和大小，不保证能正常聊天或改文件。',
     'Untested. This checks only the format and the size. Chat and file editing may not work.'),
    ('使用', 'Use'),
    ('cogpu --model {}（会申请显卡并计费）', 'cogpu --model {0} (requests a GPU, which bills)'),
    # monitor
    ('Colab 实时负载', 'Colab load'),
    ('利用率 {}', 'Use {0}'),
    ('CPU', 'CPU'),
    ('内存 {}', 'Memory {0}'),
    ('没有收到采样数据', 'No reading arrived'),
    ('没有收到监控数据', 'No reading arrived'),
    ('正在查询账号用量…', 'Reading your usage…'),
    ('账号余额 {} 单位', 'Balance {0} units'),
    ('合计 {}/小时', 'Total {0}/hour'),
    ('活动实例 {}', 'GPUs and notebooks on: {0}'),
    ('暂时查不到账号用量', 'Your usage is not available right now'),
    ('温度', 'Temperature'),
    ('功耗 {}', 'Power {0}'),
    ('显存', 'GPU memory'),
    ('暂时读不到显卡数据', 'No GPU reading right now'),
    ('推理', 'Model'),
    ('生成 {}', 'Writing {0}'),
    ('处理中 {}', 'Active {0}'),
    ('排队 {}', 'Waiting {0}'),
    ('暂无数据，模型可能还在启动', 'No data yet. The model may still be starting'),
    ('Ctrl+C 退出监控，显卡和聊天继续运行', 'Ctrl+C leaves this view. The GPU and chats go on'),
    ('Ctrl+C 退出监控', 'Ctrl+C leaves this view'),
    ('cogpu · 正在读取负载，请稍等…', 'cogpu · Reading the load…'),
    ('已退出监控。未关闭 Colab 会话。', 'Left the load view. The GPU was not turned off.'),
    ('暂时没有新数据，正在重试…', 'No new reading. Trying again…'),
    ('暂时无法获取负载，请检查 cogpu --status 后重试。', 'The load is not available. Check cogpu --status, then try again.'),
    ('无法确认会话，请检查网络，运行 cogpu login 核对登录。',
     'Could not check the GPU. Check your network, then run cogpu login to check your sign-in.'),
    # owner
    ('已拿到 {}，正在准备模型。请留意终端提示。', 'You have the {0}. Preparing the model. Watch the terminal.'),
    ('已拿到 {}，开始准备模型。', 'You have the {0}. Billing has started. Preparing the model.'),
    ('无法核对 {}。请检查网络，运行 cogpu login 核对登录。',
     'Could not check {0}. Check your network, then run cogpu login to check your sign-in.'),
    ('无法核对分配结果，停止换卡。请检查网络，运行 cogpu login 核对登录。',
     'Could not check the result of the request, so cogpu stopped. Check your network, then run cogpu login to check your sign-in.'),
    ('无法核对分配结果，请用 cogpu status 检查后再试。',
     'Could not check the result of the request. Check cogpu status, then try again.'),
    ('无法核对分配结果。', 'Could not check the result of the request.'),
    ('无法核对新会话，请用 cogpu status 检查。', 'Could not check the new GPU. Run cogpu status.'),
    ('无法核对新会话。', 'Could not check the new GPU.'),
    ('账号里多了一张没有名字的 {}，可能正在计费。如果不是你在 Colab 网页打开的，请运行 colab stop -s {} 关掉它。',
     'Your account has a new GPU ({0}) without a name. It may be billing. If you did not open it on the Colab website, run colab stop -s {1} to turn it off.'),
    ('Colab 远端操作失败', 'Colab did not run the command on the GPU'),
    ('无法确认旧倒计时已取消，请检查 cogpu status。',
     'Could not confirm that the old shutdown timer was cancelled. Check cogpu status.'),
    ('无法确认 {} 已关闭，请立即运行 cogpu status 核对计费。',
     'Could not confirm that {0} is off. Run cogpu status now, because it may still be billing.'),
    ('无法确认 {} 已关闭。',
     'Could not confirm that {0} is off. It may still be billing. Run cogpu --status in a terminal now.'),
    ('同名会话已更换，保留新会话，请检查 cogpu status。', 'Another GPU now has this name, so cogpu left it on. Check cogpu status.'),
    ('已取消。', 'Cancelled.'),
    ('正在释放显卡，请稍等…', 'Turning the GPU off…'),
    ('显卡已释放，不再计费。', 'The GPU is off and no longer bills.'),
    ('暂时联系不上 Colab，稍后再核对显卡', 'Cannot reach Colab. Checking the GPU again soon'),
    ('暂时联系不上 Colab，正在重试…', 'Cannot reach Colab. Trying again…'),
    ('暂时联系不上 Colab，会继续尝试关机。请保持网络连接，不要关闭电脑。',
     'Cannot reach Colab. cogpu goes on trying to turn the GPU off. Stay online and keep this computer on.'),
    ('上次用的是 {}', 'Last time you used {0}'),
    ('按顺序找可用的显卡：{}', 'Trying these GPUs in order: {0}'),
    ('{}。通常每轮间隔 60 秒，最多等 {} 分钟。按 Ctrl+C 取消。',
     '{0}. cogpu usually asks every 60 seconds, for up to {1} minutes. Press Ctrl+C to cancel.'),
    ('第 {} 轮，按顺序尝试：{}', 'Round {0}, in this order: {1}'),
    ('正在申请 {}（第 {}/{} 张）', 'Requesting {0} ({1} of {2})'),
    ('[显卡] {} 申请成功', '[GPU] Got {0}'),
    ('[{}] Google 暂时限制申请频率（429），本轮不再尝试其他显卡。',
     '[{0}] Google is limiting requests (429). No other GPU is tried in this round.'),
    ('[{}] {}，正在确认显卡…', '[{0}] {1}. Checking your GPUs…'),
    ('Google 暂时分配不了这张卡（503）', 'Google has none free right now (503)'),
    ('账号暂时不能用这张卡，可能是权限或额度限制', 'Your account cannot use this GPU right now, because of your plan or your quota'),
    ('Google 拒绝了申请，可能已有别的显卡开着，或到了使用上限', 'Google refused, perhaps because another GPU is on or you reached a usage limit'),
    ('Google 没有及时回应', 'Google did not answer in time'),
    ('暂时连不上 Google', 'Cannot reach Google right now'),
    ('Google 暂时限制申请频率（429），请稍后再试。', 'Google is limiting requests (429). Try again later.'),
    ('Google 要求的暂停时间超过本次等卡上限。', 'Google asked for a pause that is longer than your waiting limit.'),
    ('账号暂时不能使用所选显卡，请检查权限或额度。', 'Your account cannot use this GPU right now. Check your Colab plan and compute units.'),
    ('这次没拿到显卡（{}），请稍后再试。', 'No GPU was free this time ({0}). Try again later.'),
    ('这次没拿到显卡（{}）。请稍后再试，或用 cogpu --gpu T4 先跑较小的 gpt-oss 20B。',
     'No GPU was free this time ({0}). Try again later, or run cogpu --gpu T4 for the smaller gpt-oss 20B.'),
    ('不想等可以先取消，改用 cogpu --gpu T4。T4 通常容易拿到，跑的是较小的 gpt-oss 20B。',
     'In a hurry? Cancel and run cogpu --gpu T4. A T4 is usually easy to get and runs the smaller gpt-oss 20B.'),
    ('A100 或 L4', 'A100 or L4'),
    ('等 A100 或 L4，谁先有就用谁', 'Waiting for an A100 or L4, whichever is free first'),
    ('只等 {}', 'Waiting only for {0}'),
    ('没有申请 {}，因为还有别的显卡开着。', 'cogpu did not request a {0}, because another GPU is on.'),
    ('Google 给的是 T4，不是 A100 或 L4，{}', 'Google handed out a T4, not an A100 or L4. {0}'),
    ('剩余等卡时间不足 {} 秒，已停止申请（上限 {} 分钟）。',
     'Less than {0} seconds of waiting time were left, so cogpu stopped asking (limit: {1} minutes).'),
    ('已到 {} 分钟等待上限，停止申请。', 'No GPU was free within {0} minutes, so cogpu stopped asking.'),
    ('Google 限流，暂停申请', 'Google is limiting requests'),
    ('这轮没有空卡', 'No free GPU in this round'),
    ('{} 秒后再试 · 还可等 {} · Ctrl+C 取消', 'next try in {0} s · {1} left · Ctrl+C cancels'),
    ('{} 秒后再试 · 还可等 {}', 'next try in {0} s · {1} left'),
    ('不支持的显卡型号 {}，{}。', 'Colab gave an unsupported GPU ({0}, {1}).'),
    ('已保留原会话', 'still on'),
    ('已释放', 'turned off again'),
    ('准备模型超过 40 分钟，已停止等待。', 'Preparing the model took more than 40 minutes, so cogpu stopped.'),
    ('查看有没有能继续用的显卡', 'Looking for a GPU that is still on'),
    ('找到上次的显卡，正在核对模型。', 'Found your last GPU. Checking its model.'),
    ('使用 {} · 最多 1024 个思考 token', 'Using {0} · up to 1024 thinking tokens'),
    ('这张卡可能需要借用云端机器的内存，第一次回答会慢一些。', 'This GPU may borrow memory of its machine. The first answer takes longer.'),
    ('已选择 Google 云盘缓存，请留意授权提示。', 'Using Google Drive as a cache. Watch for the question about access.'),
    ('直接下载到 Colab 临时磁盘，不连接 Google 云盘。', 'Downloading to the temporary disk on Colab, without Google Drive.'),
    ('正在连接显卡，准备运行模型', 'Connecting to the GPU'),
    ('正在建立 SSH 连接', 'Opening the SSH connection'),
    ('正在用 SSH 检查模型', 'Checking the model over SSH'),
    ('SSH 连接失败，没有打开聊天。', 'The SSH connection failed, so no chat was opened.'),
    ('本机暂时连不上这台机器，或没有找到模型。', 'This computer cannot reach the GPU, or the model is missing.'),
    ('已重新连接 {}，并取消旧关机倒计时。', 'Connected to {0} again. The old shutdown timer is cancelled.'),
    ('模型已准备好，用时 {}。', 'The model is ready after {0}.'),
    ('最后一个聊天窗口已退出。正在保留显卡 15 分钟，请等确认后再关闭终端。',
     'The last chat has ended. Setting the GPU to turn off in 15 minutes. Wait for the confirmation before you close the terminal.'),
    ('正在断开连接并设置自动关机', 'Disconnecting and setting the shutdown timer'),
    ('已断开连接。显卡保留 15 分钟，若云盘还没存完则最多保留 40 分钟，期间计费。',
     'Disconnected. The GPU stays on for 15 minutes, or up to 40 while Google Drive is still saving. It bills until then.'),
    ('原运行时已不在，跳过保留。', 'The GPU is already gone.'),
    ('无法确认自动关机任务已启动，改为立即关闭。', 'Could not confirm the shutdown timer, so cogpu turns the GPU off now.'),
    ('这台机器已经换了，无法接着上次的任务。', 'This is no longer the same machine, so the last task cannot go on.'),
    ('找不到原来的下载进度。', 'The earlier download was not found.'),
    ('连续 5 次查不到进度，请用 cogpu status 检查。', 'Could not read the progress five times in a row. Check cogpu status.'),
    ('连续 5 次查不到进度。', 'Could not read the progress five times in a row.'),
    ('无法联系 Colab，请检查网络和 cogpu status。', 'Could not reach Colab. Check your network and cogpu status.'),
    ('Google 已经收回这台机器，下载无法继续。', 'Google took this machine back, so the download cannot go on.'),
    ('显卡的保留时间已到，它已经关机。请再运行一次。', 'The GPU had reached the end of its 15 minutes and is off. Run the command again.'),
    ('连接验证失败', 'The connection check failed'),
    ('等了 10 分钟仍没连上云盘。请重新运行 cogpu 并按提示授权。',
     'Google Drive did not connect within 10 minutes. Run cogpu again and allow access when asked.'),
    ('云盘里的模型文件已损坏。请删除云盘中 cogpu 文件夹里的这个模型，或不用 --drive 重新下载。',
     'The model files in Google Drive are damaged. Delete this model from the cogpu folder in Google Drive, or run without --drive.'),
    ('下载的模型文件不完整，请再试一次。', 'The downloaded model files are incomplete. Try again.'),
    ('云盘连接失败，请确认已允许访问，或用 cogpu --no-drive 跳过云盘。',
     'Google Drive did not connect. Allow access, or use --no-drive to go without it.'),
    ('这张卡上是 {}，5 秒后换成 {}。不用重新等卡，但要重新下载模型。现在按 Ctrl+C 可保留原来的模型。',
     'This GPU holds {0}. In 5 seconds it changes to {1}, which downloads again but needs no new GPU. Press Ctrl+C now to keep the old model.'),
    ('正在连接 Google 云盘（第 {}/2 次）。如果浏览器打开授权页，请按提示操作。',
     'Connecting to Google Drive (try {0} of 2). If your browser opens a page about access, follow it.'),
    ('正在检查能否打开云盘', 'Checking access to Google Drive'),
    ('无效的连接目录', 'Invalid connection folder'),
    ('A100 已启用 CUDA Graph 生成加速。', 'CUDA Graph speeds up this A100.'),
    ('模型已启动，但日志未确认 CUDA Graph 是否生效。', 'The model has started. The log does not show whether CUDA Graph is active.'),
    ('模型已载入内存，用时 {}。', 'The model is in memory after {0}.'),
    ('[远端推理] {}', '[Model] {0}'),
    ('{} 测试用时 {} 秒，输出 {} token', '{0} test took {1} s for {2} tokens'),
    ('启动', 'start'),
    # progress
    ('共 {}', 'Total {0}'),
    ('总用时 {}', 'Total {0}'),
    ('这一步 {}', 'this step {0}'),
    ('{} · 用时 {}', '{0} · took {1}'),
    ('已读取', 'Read'),
    ('已下载', 'Downloaded'),
    ('本步还需', 'Time left'),
    ('估算中', 'estimating'),
    ('正在收尾', 'finishing'),
    ('正在更新', 'Updating'),
    ('上次进度是 {} 秒前', 'last progress {0} s ago'),
    ('约 10 秒内', 'under 10 seconds'),
    ('约 {} 秒', 'about {0} seconds'),
    ('约 {} 分钟', 'about {0} min'),
    ('{} · 已有 {} 秒没有收到数据', '{0} · no data for {1} seconds'),
    ('{} · 平均 {} MB/s', '{0} · average {1} MB/s'),
    ('模型正在后台存到 Google 云盘，现在就能用。正常退出不会打断保存。',
     'The model is being saved to Google Drive in the background. You can use it now. Leaving the chat does not stop the saving.'),
    ('模型已存到 Google 云盘，下次可直接读取。', 'The model is saved to Google Drive and loads from there next time.'),
    ('云盘没能保存完整（{}）。这次仍可使用模型。', 'Google Drive did not save everything ({0}). The model still works this time.'),
    ('退出时云盘还在保存：{}。保存期间显卡继续计费。', 'Google Drive is still saving: {0}. The GPU bills until it is done.'),
    ('保存完成', 'saved'),
    ('保存失败', 'not saved'),
    # runtimes
    ('Colab 没有及时回应，请检查网络。', 'Colab did not answer in time. Check your network.'),
    ('无法联系 Colab，25 秒内没有回应。未申请或关闭显卡。请检查网络后再试。',
     'Colab did not answer within 25 seconds. No GPU was requested or turned off. Check your network, then try again.'),
    ('无法识别运行时名称', 'Unknown GPU name'),
    ('无法核对会话，未申请或关闭显卡。请检查网络，运行 cogpu login 核对登录。',
     'Could not check your GPUs. Nothing was requested or turned off. Check your network, then run cogpu login to check your sign-in.'),
    ('有多台机器，请用 cogpu --stop --gpu 型号，或 cogpu --stop --all。未关机。',
     'Several GPUs are on. Use cogpu --stop --gpu MODEL or cogpu --stop --all. Nothing was turned off.'),
    ('同型号有多台机器，请用 colab sessions 核对名称后单独关闭。',
     'Several GPUs of this model are on. Find the name with colab sessions and stop it on its own.'),
    ('无法识别现有显卡，请先检查 colab sessions。', 'Could not recognise the GPUs that are on. Check colab sessions first.'),
    ('无法识别 Colab 的运行时列表，停止换卡。', 'Could not read the list of GPUs from Colab, so cogpu stopped asking.'),
    # ssh
    ('SSH 正在连接（第 {} 次）', 'Connecting with SSH (try {0})'),
    ('SSH 已连接', 'SSH is connected'),
    ('SSH 已停止：原运行时已关闭或更换', 'SSH has stopped: the GPU is off or was replaced'),
    ('SSH 已停止：主机密钥校验失败，请核对原运行时', 'SSH has stopped: the identity check of the GPU failed'),
    ('SSH {}，{} 秒后重试（已失败 {} 次）', 'SSH: {0}. Next try in {1} s ({2} failed)'),
    ('暂时无法核对原运行时', 'cannot check the GPU right now'),
    ('连接中断', 'connection lost'),
    ('Colab 仍有 SSH 连接占用（429）', 'Colab still holds an SSH connection (429)'),
    ('已清理本次会话的失效连接', 'removed a dead connection'),
    ('本机端口被占用', 'a port on this computer is in use'),
    # web
    ('OpenCode 意外退出。显卡会保留 15 分钟，可以重新开始，或直接关机。',
     'OpenCode stopped unexpectedly. The GPU stays on for 15 minutes. Start again or turn it off.'),
    ('30 分钟没有聊天，已自动关机。', 'Turned off after 30 minutes without a chat.'),
    ('没有成功，请再试一次。', 'That did not work. Try again.'),
    ('OpenCode 没有按预期回应。请关机，运行 opencode upgrade --major 更新后再试。',
     'OpenCode did not answer as expected. Turn the GPU off, run opencode upgrade --major in a terminal, then try again.'),
    ('请先选一张显卡。', 'Pick a GPU first.'),
    ('聊天页没有打开，请再按一次开始聊天。', 'The chat page did not open. Start chatting again.'),
    ('这张显卡已经在别的窗口关掉了。', 'Another window turned this GPU off.'),
    ('Google 没有及时回应，但可能已经开了一张显卡。请看费用一栏。', 'Google did not answer in time, but a GPU may be on. See Cost.'),
    ('请从终端里 cogpu web 显示的完整网址打开。', 'Open the full address that cogpu web shows in the terminal.'),
    # remote
    ('这台机器的磁盘放不下这个模型，请换一个更小的模型或版本',
     'The disk of this machine is too small for the model. Choose a smaller model or version'),
    ('正在检查磁盘空间', 'Checking the disk space'),
    ('已有 {} 秒没有收到数据', 'no data for {0} seconds'),
    ('平均 {} MB/s', 'average {0} MB/s'),
    ('上一个模型没能断开 Google 云盘，这台机器不能更换模型。请运行 cogpu --stop，再重新运行 cogpu。',
     'The last model did not disconnect from Google Drive, so this machine cannot change its model. Run cogpu --stop, then start cogpu again.'),
    ('这台机器上的模型已停止运行，但显卡仍在计费。请运行 cogpu --stop 停止计费，再重新运行 cogpu。',
     'The model on this machine has stopped, but the GPU still bills. Run cogpu --stop, then start cogpu again.'),
    ('这台机器上的模型没有回应，可能还没准备好。请稍后再试，或运行 cogpu --stop 停止计费。',
     'The model on this machine does not answer. It may not be ready. Try again later, or run cogpu --stop to end the billing.'),
    ('推理软件没有装好，可能是网络问题。请运行 cogpu --stop，再重新运行 cogpu。',
     'The model software was not installed, perhaps because of the network. Run cogpu --stop, then start cogpu again.'),
    ('云盘空间不足', 'Google Drive is full'),
    ('远端转发服务没有关闭', 'The service on the GPU did not stop'),
    ('没有 Colab 运行时管理服务', 'Colab offers no way to turn this machine off'),
    ('未能设置自动关机', 'The shutdown timer was not set'),
    ('正在做准备', 'Getting ready'),
    ('后台进程已退出，最后进度 {}', 'The task on the GPU stopped. Last progress: {0}'),
    ('正在安装 vLLM，第一次需要几分钟', 'Installing vLLM, which takes a few minutes'),
    ('正在安装 llama.cpp 和 CUDA 运行库', 'Installing llama.cpp and CUDA libraries'),
    ('llama.cpp 安装包摘要不匹配', 'The llama.cpp package failed its check'),
    ('缺少完整的 AtomicChat 视觉组件', 'The image part of AtomicChat is incomplete'),
    ('加载 {}，{} 路，每个聊天 {}K', 'Loading {0} for {1} chats at once, {2}K each'),
    ('{}K 启动失败，正在用 {}K 重试', '{0}K did not start. Trying {1}K'),
    ('llama.cpp 打不开这个模型，可能还不支持，或显存不足。请换一个模型或更小的版本',
     'llama.cpp cannot open this model. It may be unsupported or too big. Choose another model or a smaller version'),
    ('AtomicChat 启动失败，llama.cpp 已退出', 'AtomicChat did not start, because llama.cpp stopped'),
    ('等待模型加载超时', 'The model took too long to load'),
    ('模型已变化，保留原服务', 'The model has changed. The old one keeps running'),
    ('服务还没有进入保留期，已保留原会话', 'The GPU is still in use and stays as it is'),
    ('旧服务未登记进程，未重启。去掉 --context 可按原容量连接',
     'The running model cannot be restarted. Leave out --context to connect with its present size'),
    ('无法确认原服务进程，未重启。去掉 --context 可按原容量连接',
     'The running model cannot be restarted. Leave out --context to connect with its present size'),
    ('原机器仍在工作或状态已变化，未重启', 'The GPU is still working or has changed, so the model was not restarted'),
    ('复用原显卡和模型文件，正在从 {}K 扩到 {}K', 'Same GPU and files. Growing the context from {0}K to {1}K'),
    ('原模型服务还未退出，请稍后重试', 'The old model has not stopped yet. Try again later'),
    ('扩容未成功，正在恢复原来的 {}K', 'The larger context did not work. Going back to {0}K'),
    ('模型未恢复，已保留原关机倒计时，请检查 cogpu --status',
     'The model did not come back. The shutdown timer still runs. Check cogpu --status'),
    ('正在补下载视觉组件', 'Downloading the image part'),
    ('正在下载 {}', 'Downloading {0}'),
    ('正在下载模型', 'Downloading the model'),
    ('Hugging Face 下载失败，请稍后重试', 'The download from Hugging Face failed. Try again later'),
    ('正在检查模型文件', 'Checking the model files'),
    ('模型文件校验失败', 'The model files failed their check'),
    ('这台机器正在运行 {}，请用 cogpu {} 重连。未关闭显卡，原倒计时不变',
     'This GPU runs {0}. Connect with cogpu {1}. The GPU is still on and its shutdown timer has not changed'),
    ('没有等到电脑确认，未更换模型，原倒计时不变',
     'Your computer did not confirm, so the model was not changed. The shutdown timer has not changed'),
    ('正在等上一个模型存好，再更换模型', 'Waiting until the last model is saved, then changing the model'),
    ('正在移除上一个模型', 'Removing the last model'),
    ('显存不足，请改用 cogpu --gpu A100 --wait', 'Not enough GPU memory. Use cogpu --gpu A100 --wait'),
    ('vLLM 启动失败，请确认显卡、驱动和内存是否符合要求', 'vLLM did not start. The GPU, its driver or its memory may not be suitable'),
    ('正在为显卡编译运行组件', 'Compiling for this GPU'),
    ('首次可能要几分钟', 'this can take a few minutes'),
    ('正在加载模型文件', 'Loading the model files'),
    ('vLLM 启动超时', 'vLLM took too long to start'),
    ('正在检查显卡', 'Checking the GPU'),
    ('当前运行时不支持指定的上下文', 'This GPU does not support the context size you asked for'),
    ('正在检查原来运行的模型', 'Checking the model that was running'),
    ('这台机器不支持当前模型配置，请重新申请 L4、A100 或 G4', 'This machine does not suit the model. Request an L4, A100 or G4'),
    ('云盘模型版本不匹配', 'The model in Google Drive is another version'),
    ('正在存到云盘', 'Saving to Google Drive'),
    ('正在从 Google Drive 读取模型', 'Reading the model from Google Drive'),
    ('正在等上一个模型存好，再打开云盘', 'Waiting until the last model is saved, then opening Google Drive'),
    ('Google Drive 挂载超时', 'Google Drive did not connect in time'),
    ('在云盘找到了模型，准备读取', 'Found the model in Google Drive'),
    ('云盘还没有这个模型，准备下载', 'The model is not in Google Drive yet. Downloading it'),
    ('云盘仍连接着，未能确认保存完成', 'Google Drive is still connected, so the saving is not confirmed'),
    ('正在把模型载入内存', 'Loading the model into memory'),
    ('正在等 Google 云盘确认保存', 'Waiting for Google Drive to confirm'),
    ('复制失败：{}', 'Copying failed: {0}'),
    ('未能确认同步完成：{}', 'Saving is not confirmed: {0}'),
    ('正在把模型存到 Google 云盘', 'Saving the model to Google Drive'),
    ('正在断开云盘连接', 'Disconnecting Google Drive'),
    ('模型已载入，可以开始连接', 'The model is loaded'),
    ('正在为 T4 编译模型程序，约需 2 分钟', 'Compiling the model program for the T4, about 2 minutes'),
    ('正在让模型试着回答一句话', 'Asking the model for a first answer'),
    ('{}，{}% {} GB', '{0}, {1}% {2} GB'),
    ('{}，{} GB', '{0}, {1} GB'),
    ('{} GB，{}', '{0} GB, {1}'),
    ('{} {}% {} GB', '{0} {1}% {2} GB'),
    ('{} 首次可能要几分钟', '{0}. This can take a few minutes'),
    ('{}，首次可能要几分钟', '{0}. This can take a few minutes'),
    ('{}，{} 秒后再试 · 还可等 {}', '{0}. Next try in {1} s · {2} left'),
    ('{}，{}/60', '{0}, {1}/60'),
)
CHINESE = re.compile("[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]")
PATTERNS = [(re.compile("((?:(?! {2}).)*?)".join(map(re.escape, chinese.rstrip("。").split("{}")))), reply) for chinese, reply in MESSAGES]


def english(text):
    """Translate one line. What has no translation stays as it is."""
    if not CHINESE.search(text):
        return text
    if text.startswith("cogpu: "):
        return "cogpu: "+english(text[7:])
    for pattern, reply in PATTERNS:
        found = pattern.fullmatch(text.rstrip("。"))
        if found:
            reply = reply.format(*map(english, found.groups()))
            return reply+"."*(text.endswith("。") and reply[-1] not in ".!?")
    if "  " in text:  # Columns, as in a progress line
        return "".join(part if part.isspace() else english(part) for part in re.split(r"( {2,})", text))
    return text.replace("、", ", ")


def both(text, unknown="That did not work. The terminal that runs cogpu web may show why."):
    """One message in each language, for the page. It never shows Chinese to an English reader."""
    shown = english(text)
    return {"zh": text, "en": unknown if CHINESE.search(shown) else shown}
