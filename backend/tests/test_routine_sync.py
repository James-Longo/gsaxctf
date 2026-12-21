"""routine.sync_main on throwaway repositories: the Monday update must never be
blocked by a checkout that is behind, diverged, or holding unpushed commits
(2026-12-21: two unpushed simulator commits stopped it and the weekend's meets
did not go up)."""
import os
import shutil
import subprocess
import tempfile

import backend.routine as rt


def g(cwd, *a):
    r = subprocess.run(['git', *a], cwd=cwd, capture_output=True, text=True)
    assert r.returncode == 0, (a, r.stderr)
    return r.stdout.strip()


def _repos():
    t = tempfile.mkdtemp()
    bare, main, other = t + '/o.git', t + '/main', t + '/other'
    g(t, 'init', '-q', '--bare', '-b', 'main', bare)
    g(t, 'clone', '-q', bare, main)
    for d in (main,):
        g(d, 'config', 'user.email', 't@t')
        g(d, 'config', 'user.name', 't')
    for fn in ('a.txt', 'b.txt'):
        with open(f'{main}/{fn}', 'w') as f:
            f.write(fn + '\n')
    g(main, 'add', '.')
    g(main, 'commit', '-qm', 'base')
    g(main, 'push', '-q', 'origin', 'main')
    g(t, 'clone', '-q', bare, other)
    g(other, 'config', 'user.email', 't@t')
    g(other, 'config', 'user.name', 't')
    return t, main, other


def _commit(repo, fn, text, mode='a', push=False):
    with open(f'{repo}/{fn}', mode) as f:
        f.write(text)
    g(repo, 'commit', '-qam', f'{fn} {text.strip()}')
    if push:
        g(repo, 'push', '-q', 'origin', 'main')


def test_diverged_with_uncommitted_edit_is_rebased_and_pushed():
    t, main, other = _repos()
    try:
        _commit(main, 'a.txt', 'local\n')
        _commit(other, 'b.txt', 'remote\n', push=True)
        with open(main + '/a.txt', 'a') as f:
            f.write('uncommitted\n')
        rt.sync_main(main)
        assert g(main, 'rev-list', '--count', 'origin/main..HEAD') == '0'
        assert g(main, 'rev-list', '--count', 'HEAD..origin/main') == '0'
        assert 'uncommitted' in open(main + '/a.txt').read()
        assert 'remote' in open(main + '/b.txt').read()
    finally:
        shutil.rmtree(t)


def test_behind_is_fast_forwarded():
    t, main, other = _repos()
    try:
        _commit(other, 'b.txt', 'remote\n', push=True)
        rt.sync_main(main)
        assert 'remote' in open(main + '/b.txt').read()
    finally:
        shutil.rmtree(t)


def test_clashing_commits_are_parked_not_lost():
    t, main, other = _repos()
    try:
        _commit(main, 'a.txt', 'mine\n', mode='w')
        _commit(other, 'a.txt', 'theirs\n', mode='w', push=True)
        rt.sync_main(main)
        assert open(main + '/a.txt').read() == 'theirs\n'
        park = g(main, 'branch', '--list', 'stranded/*').strip()
        assert park and g(main, 'show', park + ':a.txt') == 'mine'
        assert park in g(main, 'ls-remote', '--heads', 'origin')
    finally:
        shutil.rmtree(t)


def test_refuses_session_worktree():
    try:
        rt.sync_main('/tmp/x/.claude/worktrees/y')
    except SystemExit as e:
        assert 'worktree' in str(e)
    else:
        raise AssertionError('no refusal')
