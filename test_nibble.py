"""python3 -m unittest"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

TMP = tempfile.mkdtemp()
os.environ.update(NIBBLE_HOME=TMP + "/n", CLAUDE_CONFIG_DIR=TMP + "/claude", CODEX_HOME=TMP + "/codex")
import nibble as N  # noqa: E402

CWD = os.path.realpath(TMP) + "/proj"
os.makedirs(CWD)
WINDOWS = os.name == "nt"
BARE_PATH = os.path.join(os.environ.get("SYSTEMROOT", ""), "System32") if WINDOWS else "/usr/bin:/bin"
def iso():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())



def clean_env(home, **extra):
    """An environment that looks like a fresh user with no other CLIs on the PATH."""
    env = {k: v for k, v in os.environ.items() if k not in ("NIBBLE_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME")}
    return dict(env, HOME=home, USERPROFILE=home, PATH=BARE_PATH, **extra)


def tool(i, name, **a):
    return {"type": "assistant", "timestamp": iso(), "message": {"id": "m%s" % i, "model": "claude-x", "stop_reason": "tool_use", "usage": {
        "input_tokens": 10, "cache_creation_input_tokens": 90, "cache_read_input_tokens": 500, "output_tokens": 20},
        "content": [{"type": "tool_use", "id": "t%s" % i, "name": name, "input": a}]}}


def result(i, text, bad=False):
    return {"type": "user", "timestamp": iso(), "message": {"content": [{"type": "tool_result", "tool_use_id": "t%s" % i, "content": text, "is_error": bad}]}}


def say(text):
    return {"type": "assistant", "timestamp": iso(), "message": {"id": text, "stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}}


def user(text, **k):
    return dict({"type": "user", "timestamp": iso(), "message": {"content": text}}, **k)


def claude_session(lines, sid="s1"):
    d = os.path.join(TMP, "claude", "projects", N.re.sub(r"[^A-Za-z0-9]", "-", CWD))
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, sid + ".jsonl")
    with open(path, "w") as f:
        f.write("".join(json.dumps(x) + "\n" for x in lines))
    return path


def codex_patch(path):
    return {"timestamp": iso(), "type": "response_item", "payload": {"type": "function_call", "call_id": "c", "name": "exec_command", "arguments": json.dumps(
        {"cmd": "apply_patch <<'EOF'\n*** Begin Patch\n*** Update File: %s\n@@\n-a\n+b\n*** End Patch\nEOF" % path})}}


class Bar(unittest.TestCase):
    def test_usage_is_counted_once_per_message(self):
        st = N.fresh()
        for _ in range(3):
            N.feed_claude(st, tool(1, "Bash", command="ls"))
        self.assertEqual((st["inp"], st["cr"], st["out"]), (100, 500, 20))

    def test_two_clis_on_one_file(self):
        path = claude_session([tool(1, "Edit", file_path=CWD + "/src/ball.ts")], "clash")
        now = time.time()
        a = N.view_claude({"session_id": "a", "transcript_path": path, "cwd": CWD}, now)
        N.share(a, now)
        self.assertEqual(a["clash"], [])
        st = N.fresh()
        st["last"] = now
        N.feed_codex(st, codex_patch("src/ball.ts"))
        b = N.new_view("codex")
        b.update(sid="b", files=N.recent_files([st], CWD, now))
        others, _ = N.share(b, now)
        self.assertEqual([(c, f) for _, c, f in b["clash"]], [("claude", "ball.ts")])
        for cols in (76, 100, 160):
            lines = N.draw(b, others, None, cols, now, lang="en")
            self.assertLessEqual(len(lines), 3)
            self.assertIn("ball.ts", "".join(s[0] for line in lines for s in line))
            self.assertTrue(all(N.width(line) <= cols for line in lines))
        self.assertEqual(N.pose(b), "clash")
        self.assertEqual(N.recent_files([st], CWD, now + 1000), {})  # old edits do not count

    def test_no_gap_can_show_the_wrong_colour(self):
        """VS Code draws block characters a little short of the cell top: the background must be the upper pixel."""
        for i in range(42):
            v, _, _ = N.demo_view(i, 1e9)
            v["now"] = 1e9
            for line in N.critter(v, i):
                for text, fg, bg, _ in line:
                    self.assertFalse("█" in text or ("▀" in text and bg))

    def test_every_frame_fits(self):
        for i in range(42):
            for cols in (40, 74, 90, 140, 200):
                v, o, h = N.demo_view(i, 1e9)
                lines = N.draw(v, o, h, cols, 1e9 + i, dict(branch="main", dirty=2), "tr")
                self.assertTrue(all(N.width(line) <= cols for line in lines))
                if v["cli"] == "codex":
                    self.assertLessEqual(N.nodes(N.tree(lines)), 250)


def event(**item):
    return {"timestamp": iso(), "type": "event_msg", "payload": {"type": "item_completed", "item": item}}


def script(code, i="c1"):
    return {"timestamp": iso(), "type": "response_item", "payload": {"type": "custom_tool_call", "name": "exec", "call_id": i, "input": code}}


def agy(kind="PLANNER_RESPONSE", calls=(), **k):
    return dict({"type": kind, "status": "DONE", "created_at": iso(), "tool_calls": [
        {"name": n, "args": {x: json.dumps(y) for x, y in a.items()}} for n, a in calls]}, **k)


class Labels(unittest.TestCase):
    def test_the_command_that_matters_is_shown(self):
        for command, want in (("cd /Volumes/SSD/x && npm test", "npm test"), ("cd '/a b/c'; ls", "ls"), ('cd "/a b" && FOO=1 BAR="x y" node a.js', "node a.js"),
                              ("TMPDIR=/t python3 x.py", "python3 x.py"), ("export A=1 && make", "make"), ("cd /a\\ b && make", "make"),
                              ("cd /only/this", "cd /only/this"), ("A=1", "A=1"), ("cdk deploy", "cdk deploy"), ("echo a=b && ls", "echo a=b && ls")):
            self.assertEqual(N.brief("Bash", {"command": command}), "Bash " + want)
        self.assertEqual(N.script_label("await eval(load(''))(`cd /a && rg x`)"), "Bash rg x")
        started = time.time()
        N.gist("A=" * 20000)
        N.gist("cd " + "a" * 50000)
        self.assertLess(time.time() - started, 1)


class Robust(unittest.TestCase):
    def hook(self, data, **env):
        r = subprocess.run([N.sys.executable, N.__file__], input=data.encode(), stdout=subprocess.PIPE, env=dict(os.environ, **env))
        self.assertEqual(r.returncode, 0)
        return r.stdout.decode()

    def test_bar_never_goes_blank(self):
        for data in ("", "[]", "not json", "{}", '{"cwd": 5, "model": [1]}', '{"context_window": {"used_percentage": 1e400}}',
                     '{"agent_state": 3, "subagents": 7, "quota": {"a": 1}}'):
            out = self.hook(data)
            self.assertTrue(out.strip())
            self.assertNotIn("nibble:", out)

    def test_read_only_home(self):
        self.assertTrue(self.hook("{}", NIBBLE_HOME=os.path.join(N.__file__, "x")).strip())

    def test_state_from_an_older_version(self):
        path = claude_session([tool(1, "Edit", file_path=CWD + "/a.ts")], "old")
        N.save(os.path.join(N.CACHE, "s-claude-old.json"), {"main": {"off": 0, "seen": {}, "inp": 0}, "subs": {}})
        v = N.view_claude({"session_id": "old", "transcript_path": path, "cwd": CWD}, time.time())
        self.assertEqual(len(v["files"]), 1)

    def test_terminal_codes_are_stripped(self):
        out = self.hook(json.dumps({"model": {"display_name": "\x1b]0;pwned\x07\x1b[2JOpus"}, "cwd": "/tmp/\u202eevil"}))
        self.assertNotRegex(out, "pwned|\x1b\\[2J|\u202e|\x07")


def shells():
    """Everything Claude Code may run a status line with on this system."""
    if "WINEPREFIX" in os.environ:  # its PowerShell is an empty stand-in
        return []
    if not WINDOWS:
        return [["sh", "-c"]]
    import shutil
    git = shutil.which("git")
    bash = os.path.join(os.path.dirname(os.path.dirname(git)), "bin", "bash.exe") if git else ""
    return [[shutil.which("powershell"), "-NoProfile", "-Command"]] * bool(shutil.which("powershell")) + [[bash, "-c"]] * os.path.exists(bash)


SHELLS = shells()


class Processes(unittest.TestCase):
    def test_alive(self):
        p = subprocess.Popen([N.sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
        self.assertTrue(N.alive(p.pid))
        self.assertTrue(N.alive(p.pid))  # looking must not harm it
        self.assertIsNone(p.poll())
        p.communicate(b"\n")
        self.assertFalse(N.alive(p.pid))

    def test_table(self):
        self.assertEqual(N.processes()[os.getpid()][0], os.getppid())

    def test_agy_command_runs_in_its_shell(self):
        home = os.path.join(TMP, "agy home")
        os.makedirs(home + "/.gemini/antigravity-cli")
        subprocess.run([N.sys.executable, N.__file__, "install"], env=clean_env(home), check=True, stdout=subprocess.DEVNULL)
        command = N.load(home + "/.gemini/antigravity-cli/settings.json")["statusLine"]["command"]
        r = subprocess.run(command, shell=True, input=b'{"product": "antigravity"}', stdout=subprocess.PIPE, check=True)
        self.assertIn("Antigravity", r.stdout.decode())


class Install(unittest.TestCase):
    def run_in(self, home, *args):
        subprocess.run([N.sys.executable, N.__file__] + list(args), env=clean_env(home), check=True, stdout=subprocess.DEVNULL)

    def test_round_trip(self):
        home = os.path.join(TMP, "home with space")
        os.makedirs(home + "/.claude")
        os.makedirs(home + "/dotfiles")
        before = {"model": "opus", "statusLine": {"type": "command", "command": "mine"}}
        N.save(home + "/dotfiles/s.json", before)
        os.chmod(home + "/dotfiles/s.json", 0o600)
        if WINDOWS:  # links need extra rights there
            os.replace(home + "/dotfiles/s.json", home + "/.claude/settings.json")
        else:
            os.symlink(home + "/dotfiles/s.json", home + "/.claude/settings.json")
        self.run_in(home, "install")
        self.run_in(home, "install")
        after = N.load(home + "/.claude/settings.json")
        self.assertEqual((after["model"], after["statusLine"]["refreshInterval"]), ("opus", 1))
        for shell in SHELLS:
            r = subprocess.run(shell + [after["statusLine"]["command"]], input=b"{}", stdout=subprocess.PIPE, check=True)
            self.assertIn("Claude", r.stdout.decode(), shell)
        short = os.path.join(home, ".local", "bin", "nibble") + (".cmd" if WINDOWS else "")
        r = subprocess.run([short, "doctor"], env=clean_env(home), stdout=subprocess.PIPE, check=True)
        self.assertIn(N.VERSION, r.stdout.decode())
        if not WINDOWS:
            self.assertTrue(os.path.islink(home + "/.claude/settings.json"))
            self.assertEqual(os.stat(home + "/dotfiles/s.json").st_mode & 0o777, 0o600)
        self.run_in(home, "uninstall")
        self.assertEqual(N.load(home + "/.claude/settings.json"), before)
        self.assertFalse(os.path.exists(home + "/.nibble"))

    def test_second_claude_account(self):
        home = os.path.join(TMP, "two")
        os.makedirs(home + "/.claude")
        proj = os.path.realpath(home) + "/proj"
        base = clean_env(home)
        os.makedirs(proj)

        def run(*args, **env):
            r = subprocess.run([N.sys.executable, N.__file__] + list(args), cwd=proj, env=dict(base, **env), input=b'{"cwd": "/tmp"}',
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            return r.returncode, r.stdout.decode()

        self.assertNotEqual(run("account", "work", "~/.claude-work")[0], 0)  # not installed yet
        run("install")
        N.save(home + "/.claude-work/settings.json", {"keep": 1})
        self.assertEqual(run("account", "work", "~/.claude-work")[0], 0)
        self.assertNotEqual(run("account", "claude", "~/x")[0], 0)
        self.assertNotEqual(run("account", "other", "~/.claude-work")[0], 0)
        self.assertIn("nibble", N.load(home + "/.claude-work/settings.json")["statusLine"]["command"])
        for folder, text in ((".claude", "from the first"), (".claude-work", "from work")):
            d = os.path.join(home, folder, "projects", N.re.sub(r"[^A-Za-z0-9]", "-", proj))
            os.makedirs(d)
            with open(d + "/s.jsonl", "w") as f:
                f.write(json.dumps(user(text)) + "\n")
        self.assertIn("from the first", run("pass", "work", "--print")[1])
        self.assertIn("from work", run("pass", "claude", "--print")[1])
        self.assertIn("from work", run("pass", "claude", "--print", CLAUDE_CONFIG_DIR=home + "/.claude-work")[1])
        self.assertIn("@work", run(CLAUDE_CONFIG_DIR=home + "/.claude-work", COLUMNS="140")[1])
        self.assertNotIn("@", run(COLUMNS="140")[1])
        run("install")
        run("uninstall")
        self.assertEqual(N.load(home + "/.claude-work/settings.json"), {"keep": 1})

    def test_awkward_user_name_and_custom_folder(self):
        for i, extra in enumerate(({}, {"NIBBLE_HOME": os.path.join(TMP, "my tools")})):
            home = os.path.join(TMP, "Selim \u00c7\u0131\u011f %d" % i)
            os.makedirs(home + "/.claude")
            N.save(home + "/.claude/settings.json", {"a": 1})
            env = clean_env(home, **extra)
            for args in (["install"], ["install"], ["uninstall"]):
                if args == ["uninstall"]:
                    command = N.load(home + "/.claude/settings.json")["statusLine"]["command"]
                    for shell in SHELLS:
                        r = subprocess.run(shell + [command], env=env, input=b"{}", stdout=subprocess.PIPE, check=True)
                        self.assertIn("Claude", r.stdout.decode(), shell)
                subprocess.run([N.sys.executable, N.__file__] + args, env=env, check=True, stdout=subprocess.DEVNULL)
            self.assertEqual(N.load(home + "/.claude/settings.json"), {"a": 1})

    def test_windows_gets_one_plain_line(self):
        """cmd.exe would cut a long prompt at its first line and could run parts of it."""
        claude_session([user("del & echo %PATH%")], "win")
        calls = []
        saved = (N.WINDOWS, N.sys.stdout, subprocess.call, os.getcwd())
        import io
        import shutil
        which = shutil.which
        out = io.StringIO()
        out.isatty = lambda: True
        try:
            os.chdir(CWD)
            N.WINDOWS, N.sys.stdout, subprocess.call, shutil.which = True, out, lambda a, **k: calls.append(a) or 0, lambda n: n + ".cmd"
            with self.assertRaises(SystemExit):
                N.run_pass(["codex", "--run"])
        finally:
            N.WINDOWS, N.sys.stdout, subprocess.call = saved[:3]
            shutil.which = which
            os.chdir(saved[3])
        (program, prompt), = calls
        self.assertEqual(program, "codex.cmd")
        self.assertRegex(prompt, r"^Read [^\n]+\.md and continue the work it describes\.$")
        self.assertNotIn("PATH", prompt)

    def test_settings_with_comments_are_left_alone(self):
        home = os.path.join(TMP, "h2")
        os.makedirs(home + "/.claude")
        with open(home + "/.claude/settings.json", "w") as f:
            f.write("{ // mine\n}")
        self.run_in(home, "install")
        with open(home + "/.claude/settings.json") as f:
            self.assertEqual(f.read(), "{ // mine\n}")

    def test_codex_config(self):
        path = os.path.join(N.CODEX_DIR, "config.toml")
        os.makedirs(N.CODEX_DIR, exist_ok=True)
        real, N.codex_cli = N.codex_cli, lambda *a: None
        try:
            for before in ("", 'model = "x"\n', '[tui]\nstatus_line_provider = "default"\n[tui.keymap]\n', 'tui.notifications = true\n[a]\nb = 1\n',
                           "[tui] # hi\nstatus_line = [\n]\n"):
                with open(path, "w") as f:
                    f.write(before)
                self.assertTrue(N.codex_toml(True))
                with open(path) as f:
                    text = f.read()
                self.assertEqual(text.count('{ server = "nibble"'), 1)
                try:
                    import tomllib
                    self.assertEqual(tomllib.loads(text)["tui"]["status_line_provider"]["server"], "nibble")
                except ImportError:
                    pass
                N.codex_toml(False)
                with open(path) as f:
                    self.assertEqual(f.read().strip(), before.strip())
        finally:
            N.codex_cli = real


class RealLogShapes(unittest.TestCase):
    """Shapes seen in real Codex 0.177-0.179 (code mode) and agy transcripts."""

    def test_codex_code_mode(self):
        for code, label, pose in (("await eval(load(''))(`sed -n '1,9p' a.js; ls`)", "Bash sed -n '1,9p' a.js; ls", "read"),
                                  ('const r = await tools.exec_command({cmd:"rg foo src",yield_time_ms:1})', "Bash rg foo src", "search"),
                                  ("text(await tools.exec_command({cmd:`npm test`}))", "Bash npm test", "run"),
                                  ("text(await tools.apply_patch(`*** Begin Patch\n*** Update File: src/ball.ts\n@@`))", "Patch ball.ts", "type"),
                                  ("await tools.web__run({q:1})", "Web search", "search")):
            st = N.fresh()
            N.feed_codex(st, script(code))
            self.assertEqual(st["did"], label)
            v = N.new_view("codex")
            v.update(state="working", act=label)
            self.assertEqual(N.pose(v), pose)
        st = N.fresh()
        st["last"] = 5
        N.feed_codex(st, event(type="FileChange", status="completed", changes={"/p/a.ts": {"type": "update"}}))
        N.feed_codex(st, event(type="CommandExecution", exit_code=1, command=["zsh", "-lc", "npm test"]))
        self.assertEqual((list(st["files"]), st["err"]), (["/p/a.ts"], 5))

    def test_codex_subagents(self):
        import sqlite3
        os.makedirs(N.CODEX_DIR, exist_ok=True)
        for extra in ("", ", agent_path TEXT"):
            db = os.path.join(N.CODEX_DIR, "state_%d.sqlite" % (5 + bool(extra)))
            con = sqlite3.connect(db)
            con.execute("CREATE TABLE threads (id TEXT, rollout_path TEXT, agent_nickname TEXT, agent_role TEXT, model TEXT%s)" % extra)
            con.execute("CREATE TABLE thread_spawn_edges (parent_thread_id TEXT, child_thread_id TEXT, status TEXT)")
            for i in (1, 2):
                log = os.path.join(TMP, "child%d.jsonl" % i)
                done = [{"type": "event_msg", "payload": {"type": "task_complete"}}] if i == 2 else []
                with open(log, "w") as f:
                    f.write("".join(json.dumps(x) + "\n" for x in [{"type": "event_msg", "payload": {"type": "task_started"}}, script("eval(x)(`rg a`)")] + done))
                con.execute("INSERT INTO threads VALUES (?,?,?,NULL,'gpt'%s)" % (",?" if extra else ""), ("k%d" % i, log, "Rawls") + (("/root/review",) if extra else ()))
                con.execute("INSERT INTO thread_spawn_edges VALUES ('p',?,'open')", ("k%d" % i,))
            con.commit()
            con.close()
            os.utime(db, (time.time() + bool(extra),) * 2)
            v = N.Codex().view({"thread": {"id": "p"}}, time.time())
            self.assertEqual([(a["name"], a["tool"]) for a in v["agents"]], [("review" if extra else "Rawls", "Bash rg a")])
            self.assertEqual(v["done"], 1)

    def test_codex_story(self):
        s = N.Story()
        s.codex({"type": "response_item", "payload": {"type": "message", "role": "user", "content": [
            {"type": "input_text", "text": "<environment_context>x"}, {"type": "input_text", "text": "fix the net"}]}})
        s.codex(event(type="CommandExecution", id="1", exit_code=1, command=["zsh", "-lc", "npm test"], aggregated_output="FAIL net"))
        s.codex(event(type="CommandExecution", id="2", exit_code=1, command=["zsh", "-lc", "rg nothing"], aggregated_output=""))
        self.assertEqual((s.asks, s.failed), (["fix the net"], {"npm test": "FAIL net"}))

    def test_agy_before_autumn_2026(self):
        st = N.fresh()
        N.feed_agy(st, agy(calls=[("replace_file_content", {"TargetFile": "/p/a.ts"}), ("view_file", {"AbsolutePath": "/s/skills/diet/SKILL.md"})]))
        self.assertEqual((st["did"], st["skill"], list(st["files"])), ("Read SKILL.md", "diet", ["/p/a.ts"]))
        N.feed_agy(st, agy("CODE_ACTION", content="ok"))
        N.feed_agy(st, agy("SYSTEM_MESSAGE", content="exit code: 1"))
        self.assertEqual((len(st["pend"]), st["err"]), (1, 0))

    def test_agy(self):
        lines = [agy("USER_INPUT", content="<USER_REQUEST>\nadd crowd\n</USER_REQUEST>\n<ADDITIONAL_METADATA>x"),
                 agy(calls=[("update_steps", {"steps": [{"title": "draw", "status": "in_progress"}]})], input_tokens=10, cache_read_tokens=90, output_tokens=5),
                 agy("GENERIC", content="OK"), agy(calls=[("edit_file", {"Path": CWD + "/crowd.js"})]), agy("GENERIC", content="OK"),
                 agy(calls=[("run_command", {"CommandLine": "node check.mjs"})]),
                 agy("GENERIC", content="Created At: 1\nCommand exited with code 1.\n\nCommand output:\nboom")]
        path = os.path.join(TMP, "brain", "conv1", ".system_generated", "logs", "transcript.jsonl")
        os.makedirs(os.path.dirname(path))
        with open(path, "w") as f:
            f.write("".join(json.dumps(x) + "\n" for x in lines))
        now = time.time()
        v = N.view_agy({"product": "antigravity", "conversation_id": "conv1", "transcript_path": path, "cwd": CWD, "agent_state": "working"}, now)
        self.assertEqual((v["inp"], v["out"], v["hit"], v["oops"]), (10, 5, 0.9, True))
        self.assertEqual([os.path.basename(f) for f in v["files"]], ["crowd.js"])
        r = subprocess.run([N.sys.executable, N.__file__, "pass", "claude", "--from", "agy", "--print"], cwd=CWD, stdout=subprocess.PIPE, check=True)
        for want in ("> add crowd", "[~] draw", "- crowd.js", "`node check.mjs`", "boom"):
            self.assertIn(want, r.stdout.decode())


class CodexFooter(unittest.TestCase):
    def test_words_are_one_clamped_block(self):
        for cols in (40, 140):
            v, o, h = N.demo_view(19, 1e9)
            t = N.tree(N.draw(v, o, h, cols, 1e9, None, "en"))
            self.assertLessEqual(N.nodes(t), 250)
            for row in t["children"]:
                self.assertEqual(row["children"][-1]["props"], {"maxLines": 1})

    @unittest.skipUnless(WINDOWS, "Windows consoles")
    def test_width_of_another_console(self):
        other = subprocess.Popen([N.sys.executable, "-c", "import time; time.sleep(30)"], creationflags=subprocess.CREATE_NEW_CONSOLE)
        try:
            time.sleep(2)
            # in a process of its own: looking gives up the console of whoever looks
            r = subprocess.run([N.sys.executable, "-c", "import nibble; print(nibble.Terminal.console(%d), nibble.Terminal.console(%d))" % (other.pid, 2 ** 30)],
                               stdout=subprocess.PIPE, check=True, cwd=os.path.dirname(os.path.abspath(N.__file__)))
            width, none = map(int, r.stdout.split())
            self.assertGreater(width, 20)
            self.assertEqual(none, 0)
            self.assertIsNone(other.poll())
        finally:
            other.kill()
            other.wait()

    @unittest.skipIf(WINDOWS, "uses pseudo-terminals")
    def test_width_comes_from_the_narrowest_codex_window(self):
        import pty
        import fcntl
        import struct
        import termios
        fds = [pty.openpty() for _ in range(2)]
        for (_, tty), cols in zip(fds, (132, 77)):
            fcntl.ioctl(tty, termios.TIOCSWINSZ, struct.pack("HHHH", 40, cols, 0, 0))
        term = N.Terminal()
        term.find = lambda: [os.ttyname(tty) for _, tty in fds] + ["/dev/gone"]
        self.assertEqual(term.cols(), 77)
        for pair in fds:
            for fd in pair:
                os.close(fd)
        term = N.Terminal()
        term.find = lambda: []
        self.assertEqual(term.cols(), 100)

    def test_install_on_a_terminal_without_utf8(self):
        env = clean_env(os.path.join(TMP, "latin"), PYTHONIOENCODING="ascii")
        subprocess.run([N.sys.executable, N.__file__, "install", "--lang", "tr"], env=env, check=True, stdout=subprocess.DEVNULL)


class Headless(unittest.TestCase):
    """`codex exec` and `agy -p` draw no bar of their own, so the others have to notice them."""

    def test_which_commands_count(self):
        for command, cli in (("codex exec fix it", "codex"), ("/opt/x/codex --yolo -m gpt exec -", "codex"), ("codex e hi", "codex"), ("codex", ""),
                             ("codex app-server", ""), ("node /x/codex exec hi", ""), ("/bin/zsh -c codex exec hi", ""), ("agy -p hi", "agy"),
                             ("/u/bin/agy --model g --print hi", "agy"), ("agy", ""), ("agy explain -p", "agy"), ("vim codex exec", ""), ("", "")):
            self.assertEqual(N.headless_cli(command), cli, command)
        for text, seconds in (("05", 5), ("02:05", 125), ("1:00:00", 3600), ("2-03:04:05", 183845)):
            self.assertEqual(N.elapsed(text), seconds)

    def test_shown_as_agent_then_fades(self):
        now = time.time()
        N.CODEX_DIR, saved, saved_agy = os.path.join(TMP, "cx"), N.CODEX_DIR, N.AGY_DIR
        N.AGY_DIR = os.path.join(TMP, "ag")
        try:
            day = os.path.join(N.CODEX_DIR, "sessions", time.strftime("%Y/%m/%d", time.localtime(now - 30)))
            os.makedirs(day)
            with open(os.path.join(day, "rollout-%s-u1.jsonl" % time.strftime("%Y-%m-%dT%H-%M-%S", time.localtime(now - 29))), "w") as f:
                f.write(json.dumps({"timestamp": iso(), "type": "turn_context", "payload": {"model": "gpt-x"}}) + "\n" + json.dumps(script("eval(x)(`npm test`)")) + "\n")
            log = os.path.join(N.AGY_DIR, "brain", "u2", ".system_generated", "logs")
            os.makedirs(log)
            with open(log + "/transcript.jsonl", "w") as f:
                f.write(json.dumps(agy("USER_INPUT", content="x")) + "\n" + json.dumps(agy(calls=[("read_file", {"Path": "/a/b.md"})], model="gemini-x", input_tokens=700, output_tokens=300)) + "\n")
            me, path = os.getpid(), claude_session([user("go")], "boss")

            def view(at, listed):
                N.save(os.path.join(N.CACHE, "workers.json"), {"t": at, "list": listed})
                N.save(os.path.join(N.CACHE, "s-claude-boss.json"), dict(N.obj(N.load(os.path.join(N.CACHE, "s-claude-boss.json"))), owner=me))
                return N.view_claude({"session_id": "boss", "transcript_path": path, "cwd": CWD}, at)
            v = view(now, [["codex", 11, now - 30, ["", True], [5, me], []], ["agy", 12, now - 2, ["", True], [], [4, "boss"]], ["codex", 13, now - 9000, ["gpt-far", False], [77], [78, "other"]]])
            self.assertEqual([(a["name"], a["model"], a["tok"], a["tool"]) for a in v["agents"]], [("codex", "gpt-x", 0, "Bash npm test"), ("agy", "gemini-x", 1000, "Read b.md")])
            self.assertEqual([g["cli"] for g in v["guests"]], ["codex"])  # someone else's run
            text = "".join(s[0] for line in N.draw(v, v["guests"], None, 150, now, None, "en") for s in line)
            for want in ("2 agents running", "gpt-x", "gemini-x", "also on:", "2h30m"):
                self.assertIn(want, text)
            v = view(now + 5, [["agy", 12, now - 2, ["", True], [me], []]])
            self.assertEqual((len(v["agents"]), v["done"]), (1, 1))
            self.assertEqual(view(now + 60, [])["done"], 2)
            self.assertEqual(view(now + 300, [])["done"], 0)  # no "2 agents done" for the rest of the day
        finally:
            N.CODEX_DIR, N.AGY_DIR = saved, saved_agy
            os.remove(os.path.join(N.CACHE, "workers.json"))

    @unittest.skipIf(WINDOWS, "needs ps")
    def test_found_in_the_process_table(self):
        p = subprocess.Popen(["codex", "7"], executable="/bin/sleep")  # recent macOS kills a copy of it
        try:
            real, N.headless_cli = N.headless_cli, lambda c: "codex" if c.split()[:2] == ["codex", "7"] else ""
            time.sleep(1.2)
            if os.path.exists(os.path.join(N.CACHE, "workers.json")):
                os.remove(os.path.join(N.CACHE, "workers.json"))
            now = time.time()
            (cli, pid, start, flags, chain, mark), = N.workers(now)
            self.assertEqual((cli, pid), ("codex", p.pid))
            self.assertIn(os.getpid(), chain)
            self.assertEqual(flags, ["", True])
            self.assertLess(abs(now - start), 5)
        finally:
            N.headless_cli = real
            p.kill()
            p.wait()
            os.remove(os.path.join(N.CACHE, "workers.json"))

    def test_flags(self):
        self.assertEqual(N.run_flags('codex exec --ephemeral --skip-git-repo-check -m gpt-5.5 -c x="y" secret words'), ["gpt-5.5", False])
        self.assertEqual(N.run_flags("agy --model=gemini-3-pro -p hello"), ["gemini-3-pro", True])
        self.assertEqual(N.run_flags("codex exec fix the bug"), ["", True])
        far = "codex exec --ephemeral -C /tmp " + "-c a.b=1 " * 12 + "-m gpt-far words"
        self.assertEqual(N.run_flags(far), ["gpt-far", False])
        self.assertEqual(N.run_flags('codex exec -c model="gpt-c" words'), ["gpt-c", True])
        self.assertEqual(N.run_flags('codex exec -c model_reasoning_effort="low" words'), ["", True])

    def test_renewal_time_stays_next_to_the_forecast(self):
        now = float(int(time.time()) // 60 * 60)
        renews = "\u21bb" + time.strftime("%H:%M", time.localtime(now + 265 * 60))
        for used, early in ((3, False), (12, True), (100, False)):
            v = N.new_view("claude")
            v["limits"] = [dict(win=300, pct=used, reset=now + 265 * 60)]
            text = "".join(s[0] for line in N.draw(v, [], None, 150, now, None, "tr") for s in line)
            self.assertIn(renews, text)
            self.assertEqual("biter" in text, early)

    def test_default_model(self):
        saved, N.CODEX_DIR = N.CODEX_DIR, tempfile.mkdtemp(dir=TMP)
        try:
            self.assertEqual(N.default_model(), "")
            with open(os.path.join(N.CODEX_DIR, "config.toml"), "w") as f:
                f.write('model_provider = "x"\nmodel = "gpt-top"\n[profiles.a]\nmodel = "gpt-other"\n')
            self.assertEqual(N.default_model(), "gpt-top")
        finally:
            N.CODEX_DIR = saved

    @unittest.skipIf(WINDOWS, "needs ps")
    def test_the_session_that_started_a_run(self):
        env = dict(os.environ, CLAUDE_PID="4242", CLAUDE_CODE_SESSION_ID="ab-cd")
        p = subprocess.Popen([sys.executable, "-c", "import time; print(1, flush=True); time.sleep(20)"], env=env, stdout=subprocess.PIPE)
        try:
            p.stdout.readline()
            self.assertEqual(N.launched_by(p.pid), [4242, "abcd"])
        finally:
            p.kill()
            p.wait()
            p.stdout.close()

    def test_owner_skips_shells(self):
        table, N.processes = N.processes, lambda: {os.getppid(): (900001, "zsh"), 900001: (900002, "-bash"), 900002: (1, "claude")}
        try:
            self.assertEqual(N.owner({}), 0 if WINDOWS else 900002)
        finally:
            N.processes = table


class Warn(unittest.TestCase):
    """The note an agent gets when another open session changed the file it just edited."""

    def setUp(self):
        for folder in ("edits", "live"):
            N.keep(os.path.join(N.CACHE, folder, "x.json"), {})
            for name in os.listdir(os.path.join(N.CACHE, folder)):
                os.remove(os.path.join(N.CACHE, folder, name))
        self.now, self.pid, self.owner = time.time(), os.getpid(), N.owner_pid
        N.owner_pid = lambda name: self.pid

    def tearDown(self):
        N.owner_pid = self.owner

    def claude(self, sid="a", file="ball.ts", later=0):
        return N.after_edit({"session_id": sid, "cwd": CWD, "tool_name": "Edit", "tool_input": {"file_path": os.path.join(CWD, file)}}, self.now + later)

    def codex(self, sid="b", file="ball.ts", later=0):
        patch = "*** Begin Patch\n*** Update File: %s\n@@\n-a\n+b\n*** End Patch" % file
        return N.after_edit({"session_id": sid, "cwd": CWD, "tool_name": "apply_patch", "tool_input": {"command": patch}}, self.now + later)

    def test_each_change_is_told_once(self):
        self.assertEqual(self.claude(), "")
        self.pid = os.getppid()
        self.assertEqual(self.codex(file="other.ts"), "")
        self.assertIn("a claude session that is still open edited %s 2m ago" % os.path.realpath(os.path.join(CWD, "ball.ts")), self.codex(later=120))
        self.assertEqual(self.codex(later=130), "")
        self.pid = os.getpid()
        self.assertIn("a codex session", self.claude(later=140))
        self.assertEqual(self.claude(later=150), "")

    def test_no_note_about_old_closed_or_own_work(self):
        self.claude()
        self.assertEqual(self.claude("after-clear"), "")  # same process
        self.pid = os.getppid()
        self.assertEqual(self.codex(later=1000), "")
        N.keep(os.path.join(N.CACHE, "edits", "claude-gone.json"), dict(cli="claude", pid=2 ** 22 + 1, files={os.path.join(CWD, "c.ts"): self.now}))
        self.assertEqual(self.codex(file="c.ts"), "")

    def test_backslashes_in_a_patch(self):
        self.codex(file="src\\deep\\ball.ts")
        files = N.load(os.path.join(N.CACHE, "edits", "codex-b.json"))["files"]
        self.assertTrue(next(iter(files)).endswith("src\\deep\\ball.ts"), files)

    def test_change_behind_my_back_by_a_session_that_closed(self):
        self.claude()
        self.pid = 2 ** 22 + 1
        self.codex(later=10)
        self.pid = os.getpid()
        self.assertIn("a codex session edited", self.claude(later=20))
        self.assertEqual(self.claude(later=30), "")

    def test_sessions_known_only_from_their_bar(self):
        N.keep(os.path.join(N.CACHE, "live", "agy-z.json"), dict(cli="agy", t=self.now, files={os.path.join(CWD, "ball.ts"): self.now - 60}))
        self.assertIn("an agy session", self.claude())

    def test_same_file_in_another_worktree(self):
        repo, tree = os.path.join(CWD, "repo"), os.path.join(CWD, "side tree")
        git = ["git", "-c", "user.name=n", "-c", "user.email=n@n", "-C", repo]
        os.makedirs(os.path.join(repo, "src"))
        open(os.path.join(repo, "src", "a.ts"), "w").close()
        for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "x"], ["worktree", "add", "-qb", "side", tree]):
            subprocess.run(git + args, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        here, there = os.path.join(repo, "src", "a.ts"), os.path.join(tree, "src", "a.ts")
        self.assertEqual(N.in_repo(here), N.in_repo(there))
        self.assertIsNone(N.in_repo(os.path.join(os.path.realpath(TMP), "no-repo.ts")))
        self.assertEqual(self.claude(file=here), "")
        self.pid = os.getppid()
        self.assertEqual(self.codex(file=os.path.join(tree, "a.ts")), "")  # another path in the repo
        note = self.codex(file=there, later=60)
        self.assertIn("another worktree", note)
        self.assertIn(os.path.realpath(here), note)
        self.assertNotIn("not the only agent", note)
        self.assertEqual(self.codex(file=there, later=70), "")
        views = []
        for cli, path in (("claude", here), ("codex", there)):
            v = N.new_view(cli)
            v.update(sid="w" + cli, now=self.now, files={os.path.realpath(path): self.now})
            others, _ = N.share(v, self.now)
            views.append(v)
        self.assertEqual((v["clash"], [m[1:] for m in v["merge"]]), ([], [("claude", "a.ts")]))
        for lang in ("en", "tr"):
            for cols in (76, 100, 160):
                lines = N.draw(v, others, None, cols, self.now, lang=lang)
                self.assertTrue(all(N.width(line) <= cols for line in lines))
        self.assertIn("birleştirirken", "".join(s[0] for line in lines for s in line))

    def test_bad_input_says_nothing(self):
        for text in ("", "[]", "{", '{"tool_input": 3}', '{"tool_input": {"file_path": 5}}'):
            r = subprocess.run([sys.executable, N.__file__, "after-edit"], input=text.encode(), stdout=subprocess.PIPE, check=True)
            self.assertEqual(r.stdout, b"", text)

    def test_on_and_off(self):
        home = os.path.join(TMP, "warn home")
        os.makedirs(home + "/.claude")
        os.makedirs(home + "/.codex")
        mine = {"hooks": {"PostToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "mine"}]}]}}
        N.save(home + "/.claude/settings.json", mine)

        def run(*args):
            subprocess.run([sys.executable, N.__file__] + list(args), env=clean_env(home), check=True, stdout=subprocess.DEVNULL)

        run("install")
        self.assertEqual(N.load(home + "/.claude/settings.json")["hooks"], mine["hooks"])  # off unless asked for
        run("warn", "on")
        run("install")
        groups = N.load(home + "/.claude/settings.json")["hooks"]["PostToolUse"]
        self.assertEqual((len(groups), groups[0]), (2, mine["hooks"]["PostToolUse"][0]))
        self.assertEqual(len(N.load(home + "/.codex/hooks.json")["hooks"]["PostToolUse"]), 1)
        edit = json.dumps({"session_id": "q", "cwd": home, "tool_name": "Write", "tool_input": {"file_path": home + "/f"}}).encode()
        for shell in SHELLS:
            subprocess.run(shell + [groups[1]["hooks"][0]["command"]], input=edit, env=clean_env(home), stdout=subprocess.PIPE, check=True)
        self.assertTrue(os.path.exists(home + "/.nibble/cache/edits/claude-q.json"))
        run("uninstall")
        self.assertEqual(N.load(home + "/.claude/settings.json"), mine)
        self.assertFalse(os.path.exists(home + "/.codex/hooks.json"))


class Pass(unittest.TestCase):
    def story(self, lines):
        s = N.Story()
        for x in lines:
            s.claude(x)
        return s

    def test_extract(self):
        s = self.story([user("add dunk animation"), user("noise", isMeta=True), user("<command-name>/model</command-name>"),
                        tool(1, "Write", file_path=CWD + "/dunk.ts"), result(1, "ok"),
                        tool(2, "Bash", command="npm test"), result(2, "FAIL dunk.test.ts", True),
                        tool(3, "TaskCreate", subject="write tests"), result(3, "ok"), tool(4, "TaskUpdate", taskId="1", status="in_progress"),
                        user("now fix the test"), say("Looking at the test.")])
        t = N.handover(s, "claude", CWD)
        for want in ("> add dunk animation", "> now fix the test", "- dunk.ts", "`npm test`", "FAIL dunk.test.ts", "[~] write tests", "> Looking at the test."):
            self.assertIn(want, t)
        self.assertNotIn("noise", t)
        self.assertNotIn("/model", t)

    def test_old_failure_is_dropped(self):
        s = self.story([tool(1, "Bash", command="npm test"), result(1, "boom", True), user("fix it"), user("ok, next thing")])
        self.assertEqual(s.failed, {})

    def test_fixed_failure_is_dropped(self):
        s = self.story([tool(1, "Bash", command="npm test"), result(1, "boom", True), tool(2, "Bash", command="npm test"), result(2, "pass")])
        self.assertNotIn("boom", N.handover(s, "claude", CWD))

    def test_secrets_are_hidden(self):
        for bad in ("sk-ant-REDACTED", "ghp_abcdefghijklmnop1234", "API_KEY=supersecretvalue", '"password": "hunter2hunter2"',
                    "Authorization: Bearer abcdefghijklmnopqrst"):
            t = N.redact("x " + bad + " y")
            self.assertIn("[hidden]", t, bad)
            self.assertNotRegex(t, "ant-api03|abcdefgh|supersecret|hunter2", bad)
        self.assertEqual(N.redact("used 84k tokens in ball.ts"), "used 84k tokens in ball.ts")

    def test_size_stays_small(self):
        s = self.story([user("x" * 50000) for _ in range(30)] + [say("y" * 50000)])
        self.assertLess(len(N.handover(s, "claude", CWD)), 14000)

    def test_command(self):
        claude_session([user("merhaba çöz şunu"), say("tamam")], "cmd")
        env = dict(os.environ, NIBBLE_LANG="tr")
        r = subprocess.run([N.sys.executable, N.__file__, "pass", "codex", "--print"], cwd=CWD, env=env, stdout=subprocess.PIPE, check=True)
        self.assertIn("merhaba çöz şunu", r.stdout.decode())
        # handing over keeps the old session from raising clashes about the same files
        edit = claude_session([user("go"), tool(1, "Edit", file_path=CWD + "/h.ts")], "9f1c-ab-handed")
        subprocess.run([N.sys.executable, N.__file__, "pass", "codex"], cwd=CWD, env=env, stdout=subprocess.DEVNULL, check=True)
        v = N.view_claude({"session_id": "9f1c-ab-handed", "transcript_path": edit, "cwd": CWD}, time.time())
        self.assertTrue(v["files"])
        N.share(v, time.time() + 1)
        self.assertEqual(v["files"], {})
        r = subprocess.run([N.sys.executable, N.__file__, "pass", "claude", "--from", "codex"], cwd=CWD, env=env, stderr=subprocess.PIPE)
        self.assertNotEqual(r.returncode, 0)  # nothing from Codex to hand to Claude


if __name__ == "__main__":
    unittest.main()
