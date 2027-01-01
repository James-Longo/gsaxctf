"""
routine.py - the site update routine's code steps.

This replaces the weekly GitHub Action. A scheduled agent routine (with a
browser tool) runs the agent procedure in
docs/agents/update-routine.md, which calls these steps and adds what code
can't do: fetching Five K Sport files in the browser, reading results by hand
when verification fails, and the athlete-identity review.

    python3 -m backend.routine plan       # what's in season and what to run (JSON)
    python3 -m backend.routine scrape     # sub5, season(s) in progress: download, parse, sync (+ manifest, meet links, athlete catalog)
    python3 -m backend.routine qaqc       # score verification + event-section check of the meets added since the last run (JSON)
    python3 -m backend.routine sources    # MileSplit listings of the seasons in progress vs the meet ledger (JSON)
    python3 -m backend.routine downstream # every site product of the seasons in progress, rebuilt every run
    python3 -m backend.routine check      # production build + tests
    python3 -m backend.routine publish --yes   # commit and push (GitHub Pages deploys on push)

State between runs (the meets already reported) lives in
backend/data/routine_state.json, which is local to this computer.
"""

import argparse
import json
import os
import subprocess
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, 'backend', 'data')
STATE_PATH = os.path.join(DATA, 'routine_state.json')
UI = os.path.join(BASE, 'ui')

SPORT_OF = {'XC': 'xc', 'Indoor': 'indoor', 'Outdoor': 'outdoor'}

# What a publish commits: the site's data and the pipeline's tracked state.
# Athlete decisions, the athlete catalog and its review queue are internal
# artifacts that stay on this computer (.gitignore).
PUBLISH_PATHS = [
    'ui/public/data',
    'backend/data/scrape_state.json',
    'backend/data/parsed_results',
    'backend/data/sub5_archive',
    'backend/data/fiveks_archive',
    'backend/data/meet_verification.json',
    'backend/data/qaqc_flags.json',
    'backend/web_date_mapping.json',
    'backend/web_meet_mapping.json',
    'backend/web_url_mapping.json',
]


def _load_json(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _save_state(state):
    with open(STATE_PATH, 'w', encoding='utf-8') as f:
        json.dump(state, f, indent=1, sort_keys=True)


def _offset(md):
    from backend.json_store import _season_offset
    return _season_offset(int(md[:2]), int(md[3:5]))


def in_season(today=None):
    """Season types whose window (from the manifest) contains today."""
    today = today or date.today()
    windows = _load_json(os.path.join(UI, 'public', 'data', 'manifest.json'), {}).get('season_windows', {})
    t = _offset(today.strftime('%m-%d'))
    return sorted(s for s, w in windows.items() if _offset(w['start']) <= t <= _offset(w['end']))


RESULT_GRACE = 9     # days after the last championship meet: the next Monday's
                     # run still publishes, so the state meets get their results


def xc_sim_due(today=None):
    """The XC predictions are published while this season's championship groups
    exist, through the Monday after their last meet (which adds its result)."""
    today = today or date.today()
    groups = _load_json(os.path.join(DATA, 'xc_groups.json'), {}).get(str(today.year))
    if not groups:
        return False, 'no championship groups for this season (backend/data/xc_groups.json)'
    last = max(m['date'] for m in groups.get('meets', []))
    if today > date.fromisoformat(last) + timedelta(days=RESULT_GRACE):
        return False, f'season over (last championship meet {last})'
    return True, f'championship meets through {last}'


def checkout_problem(base=None):
    """Why this checkout must not run the routine, or None. The routine runs in
    the main checkout on main. Never in a folder under .claude/worktrees/:
    those are other sessions' checkouts with work in progress (on 2026-11-16
    the routine ran inside one, because the main checkout was stale, and its
    files mixed with that session's edits). Being behind or diverged is not a
    problem: sync_main settles it."""
    base = base or BASE
    if '/.claude/worktrees/' in os.path.realpath(base) + '/':
        return f'{base} is a session worktree, not the main checkout'
    branch = _git(base, 'rev-parse', '--abbrev-ref', 'HEAD').stdout.strip()
    if branch != 'main':
        return f'on branch {branch!r}, not main'
    return None


LOCK_HOURS = 4  # a lock older than this is a run that died; ignore it


def _git(base, *a, check=False):
    r = subprocess.run(['git', *a], cwd=base, capture_output=True, text=True)
    if check and r.returncode:
        raise SystemExit(f'routine: git {" ".join(a)} failed: {r.stderr.strip() or r.stdout.strip()}')
    return r


def lock_path(base=None):
    """routine-running in the repository's shared git folder, so every worktree
    (the older-data loop's included) sees it."""
    common = _git(base or BASE, 'rev-parse', '--path-format=absolute', '--git-common-dir').stdout.strip()
    return os.path.join(common, 'routine-running')


def routine_running(base=None):
    """True while a routine run holds the lock (set by plan, cleared by publish)."""
    p = lock_path(base)
    if not os.path.exists(p):
        return False
    import time
    return time.time() - os.path.getmtime(p) < LOCK_HOURS * 3600


def lock():
    with open(lock_path(), 'w') as f:
        f.write(date.today().isoformat() + '\n')


def unlock():
    """End of a run that does not publish (nothing new, or a failed step)."""
    if os.path.exists(lock_path()):
        os.remove(lock_path())


def sync_main(base=None):
    """Bring the main checkout level with origin/main and send up every commit it
    holds. Pushes from other checkouts (the older-data loop) are taken in, and
    commits made on main but never pushed are rebased onto origin/main and pushed,
    so nothing waits on this computer for the site. Edits not yet committed are
    kept (--autostash). On 2026-12-21 two unpushed simulator commits left main
    diverged and the routine stopped without publishing the weekend's meets."""
    base = base or BASE
    if '/.claude/worktrees/' in os.path.realpath(base) + '/':
        raise SystemExit(f'routine: {base} is a session worktree, not the main checkout')
    branch = _git(base, 'rev-parse', '--abbrev-ref', 'HEAD').stdout.strip()
    if branch != 'main':
        raise SystemExit(f'routine: the main checkout is on branch {branch!r}, not main')
    for attempt in range(3):
        _git(base, 'fetch', '-q', 'origin', check=True)
        ahead = int(_git(base, 'rev-list', '--count', 'origin/main..HEAD').stdout.strip() or 0)
        behind = int(_git(base, 'rev-list', '--count', 'HEAD..origin/main').stdout.strip() or 0)
        if behind:
            if ahead:
                r = _git(base, 'rebase', '--autostash', 'origin/main')
                if r.returncode:
                    # they clash with what is on origin: park them on a branch (kept, and pushed so
                    # they are not only on this computer) and carry on from origin/main
                    _git(base, 'rebase', '--abort')
                    park = f'stranded/{date.today().isoformat()}-{_git(base, "rev-parse", "--short", "HEAD").stdout.strip()}'
                    _git(base, 'branch', park, check=True)
                    _git(base, 'push', '-q', 'origin', park)
                    _git(base, 'reset', '-q', '--keep', 'origin/main', check=True)
                    print(f'sync: STRANDED {ahead} local commit(s) clash with origin/main; parked on branch '
                          f'{park} (also on GitHub) for a person to merge; main now = origin/main')
                    return
                print(f'sync: rebased {ahead} local commit(s) onto {behind} new on origin/main')
            else:
                _git(base, 'merge', '--ff-only', '--autostash', 'origin/main', check=True)
                print(f'sync: fast-forwarded {behind} commit(s) from origin/main')
        if not ahead:
            return
        if _git(base, 'push', '-q', 'origin', 'main').returncode == 0:
            print(f'sync: pushed {ahead} commit(s) to origin/main')
            return
        # someone pushed between the fetch and the push: fetch and rebase again
    raise SystemExit('routine: push to origin/main kept losing the race; try again')


def _require_checkout(sync=True):
    why = checkout_problem()
    if why:
        raise SystemExit(f'routine: refusing to run: {why}')
    if sync:
        sync_main()


def plan():
    _require_checkout()
    lock()  # the older-data loop holds its pushes until publish or unlock
    today = date.today()
    seasons = in_season(today)
    due, why = xc_sim_due(today)
    out = dict(date=today.isoformat(), in_season=seasons,
               fiveksport=('XC' in seasons), xc_postseason=dict(due=due, why=why))
    try:
        from backend import fiveksport
        out['fiveksport_pending'] = len(fiveksport.pending(today.year)) if 'XC' in seasons else 0
    except Exception as e:  # noqa: BLE001 - network
        out['fiveksport_pending'] = f'unavailable: {e}'
    print(json.dumps(out, indent=1))
    return out


LATE_POSTINGS = 14   # days after a season's window closes that its index is still read (late results)


def current_seasons(today=None):
    """(year, season) of the seasons in progress, and of one whose window closed in the last
    LATE_POSTINGS days. Cross country and outdoor are the calendar year's; an indoor season that
    starts in December belongs to the next year (Indoor 2027 = winter 2026-27)."""
    today = today or date.today()
    out = []
    for d in (today, today - timedelta(days=LATE_POSTINGS)):
        for s in in_season(d):
            y = today.year + 1 if s == 'Indoor' and today.month >= 7 else today.year
            if (str(y), s) not in out:
                out.append((str(y), s))
    return out


def scrape():
    """sub5 for the season(s) in progress only (index pages re-read; files already synced are
    skipped), then the store, manifest, meet links and athlete catalog. Older seasons are not
    touched here: their files are another process's work (docs/agents/update-routine.md)."""
    from backend.scraper_v2 import Sub5ScraperV2, SEASONS
    want = current_seasons()
    configs = [c for c in SEASONS if (str(c['year']), c['season']) in want]
    missing = [w for w in want if w not in {(str(c['year']), c['season']) for c in configs}]
    if missing:
        print(json.dumps(dict(warning=f'no sub5 index configured for {missing} (backend/scraper_v2.py SEASONS)')))
    n = 0
    if configs:
        n = Sub5ScraperV2(progress_callback=lambda *a, **k: None).run_full_scrape(seasons=configs)
    print(json.dumps(dict(seasons=want, new_performances=n)))
    return n


def sources():
    """Every listed meet of the season(s) in progress that we don't hold, whatever sub5 shows.
    sub5 is one source of several: in 2026 MileSplit supplied 49 of 123 Indoor files, 106 of 206
    Outdoor and 166 of 192 XC (the southern conferences, SMMSAC, WMC, KVAC, SMAA, post there, not on
    sub5), and on 2026-12-07 sub5 had no 2027 Indoor page at all, so the run stopped at 'no new
    results' and missed EMITL Meet 1B. MileSplit's lists are refetched (a cached list never shows a
    later posting), the ledger is rebuilt, and each missing high-school or middle-school meet is
    printed: the routine fills them (docs/agents/update-routine.md, 'Source sweep')."""
    from backend import meet_ledger, milesplit
    want = current_seasons()
    for y, s in want:
        try:
            milesplit.listing(y, s, fresh=True)
        except SystemExit as e:   # a fetch refused (HTTP error): report it, never retry around a block
            print(json.dumps(dict(season=f'{y} {s}', milesplit_list_error=str(e))))
    rows = meet_ledger.build()
    out = []
    for r in rows:
        if (str(r['year']), r['season']) in want and r['status'] in ('missing', 'not_found'):
            kinds = {x.get('kind') for x in r['listed']}
            if kinds & {'hs', 'ms', None}:
                out.append(dict(season=f"{r['year']} {r['season']}", status=r['status'], date=r['date'], name=r['name'],
                                urls=[x.get('url') for x in r['listed'] if x.get('url')]))
    print(json.dumps(dict(seasons=want, missing=len([o for o in out if o['status'] == 'missing']),
                          not_found=len([o for o in out if o['status'] == 'not_found']), meets=out), indent=1))
    return out


OUTLIER_REPORT = 1.6   # ratio to the runner's own median at which a new mark is read on its sheet


def qaqc():
    """Score verification for every meet, then a report of the meets added
    since the last routine run: verified / mismatch / no rankings."""
    import io
    import contextlib
    from backend import qaqc as q
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        q.check_meet_scoring()
        q.check_result_order()
        # the incorrect-entry flags the meet ledger reads (backend/data/qaqc_flags.json)
        all_perfs, _by_file = q.load_all_performances()
        flags = []
        q.check_athlete_outliers(all_perfs, flags)
        q.check_duplicate_meets(all_perfs, flags)
        q.check_gender_bleed(all_perfs, flags)
        q.check_event_sections(all_perfs, flags)
        # races under the wrong distance and marks that do not fit their place, over the whole
        # season: a first meet can only be judged once its runners have raced elsewhere
        from backend import race_checks
        synced = set(_load_json(os.path.join(DATA, 'scrape_state.json'), {}).get('synced_meets', {}))
        race_flags = race_checks.check(all_perfs, current_seasons(), synced)
        del all_perfs, _by_file
        with open(os.path.join(DATA, 'qaqc_flags.json'), 'w', encoding='utf-8') as f:
            json.dump(flags, f, indent=1, ensure_ascii=False)
        entry_flags = flags
        # indoor/outdoor: printed points / fitted tables through the school
        # catalog (backend/track_verify.py) replace the legacy track check
        from backend import track_verify
        track_verify.save(track_verify.check_all(quiet=True))
    state = _load_json(STATE_PATH, {})
    seen = set(state.get('reported_meets', []))
    if not seen:
        # first run: everything already in the store counts as reported
        seen = set(synced)
        state['reported_meets'] = sorted(seen)
        _save_state(state)
        print(json.dumps(dict(first_run=True, meets=len(seen))))
        return {}
    ver = _load_json(os.path.join(DATA, 'meet_verification.json'), {})
    new = sorted(synced - seen)
    report = {k: ver.get(k, {}).get('status', 'not checked') for k in new}
    # Five K Sport files carry their own verification (fiveksport.verify)
    counts = {}
    for v in report.values():
        counts[v] = counts.get(v, 0) + 1
    # marks that belong to another event (qaqc check 16): a whole section's
    # median, so a single great or bad day never shows up here
    with contextlib.redirect_stdout(io.StringIO()):
        perfs, _ = q.load_all_performances()
        flags = []
        q.check_event_sections(perfs, flags)
    # a race flag is shown until the run that saw it publishes, then not again
    reported = set(state.get('reported_race_flags', []))
    state['pending_race_flags'] = sorted({race_checks.flag_key(f) for f in race_flags})
    _save_state(state)
    race_flags = [f for f in race_flags if race_checks.flag_key(f) not in reported]
    new_set = set(new)
    odd = [f for f in flags if f"{f['year']}_{f['season']}_{f['meet']}" in new_set]
    out = dict(new_meets=len(new), by_status=counts,
               mismatches=[k for k, v in report.items() if v == 'mismatch'],
               odd_sections=[f for f in odd if f['check'] == 'event-section'],
               unreadable_times=[f for f in odd if f['check'] == 'malformed-time'],
               # a mark 1.6x+ better than the runner's own median in that event:
               # read each on its sheet (docs/agents/update-routine.md, "Outlier marks")
               outliers=sorted((f for f in entry_flags if f['check'] == 'athlete-outlier'
                                and f.get('ratio', 0) >= OUTLIER_REPORT
                                and f"{f['year']}_{f['season']}_{f['meet']}" in new_set),
                               key=lambda f: -f['ratio']),
               # read each on its sheet (update-routine.md, "Race checks")
               wrong_distance=[f for f in race_flags if f['check'] == 'wrong-distance'],
               misplaced_marks=[f for f in race_flags if f['check'] == 'misplaced-mark'],
               live_check=_live_check(new),
               report=report)
    print(json.dumps(out, indent=1))
    return out


def _live_check(new):
    """New MileSplit files whose meet has a MileSplit Live page and that miss something Live
    shows (events, relay legs, team scores): read those on Live before signing off."""
    from backend import milesplit
    out = {}
    for k in new:
        year, season, stem = k.split('_', 2)
        path = os.path.join(DATA, 'parsed_results', year, season, stem + '.json')
        if not stem.startswith('ms-') or not os.path.exists(path):
            continue
        gaps = milesplit.live_gaps(_load_json(path, {}))
        url = milesplit.live_url(stem) if gaps else None
        if gaps and url:
            out[k] = dict(live=url, gaps=gaps)
    return out


def mark_reported():
    """After the agent has dealt with this run's QAQC report."""
    synced = set(_load_json(os.path.join(DATA, 'scrape_state.json'), {}).get('synced_meets', {}))
    state = _load_json(STATE_PATH, {})
    state['reported_meets'] = sorted(synced)
    state['reported_race_flags'] = sorted(set(state.get('reported_race_flags', []))
                                          | set(state.pop('pending_race_flags', [])))
    state['last_run'] = date.today().isoformat()
    _save_state(state)


def downstream():
    """Every site product built from the seasons in progress, rebuilt on every Monday run
    whether or not new results came in: the store, manifest, meet links, athlete catalog and
    registry and Owen's Predictor (the one-season resync), the track championships' results,
    the XC course table, and the XC postseason predictions while they are due."""
    want = current_seasons()
    print(json.dumps(dict(downstream=[f'{y} {s}' for y, s in want])))
    for year, season in want:
        subprocess.run([sys.executable, '-m', 'backend.scraper_v2', '--resync-only', '--years', year,
                        '--season', season], cwd=BASE, check=True)
        if season in ('Indoor', 'Outdoor'):
            subprocess.run([sys.executable, '-m', 'backend.track_champ_results', '--year', year,
                            '--season', season], cwd=BASE, check=True)
        if season == 'XC':
            subprocess.run([sys.executable, '-m', 'backend.xc_course_model'], cwd=BASE, check=True)
    due, why = xc_sim_due()
    # (past seasons' predictions follow corrections to older data: rebuilt by that work, not here)
    print(json.dumps(dict(xc_postseason=dict(current=due, why=why))))
    if not due:
        return False
    which = 'current'
    env = dict(os.environ, PYTHONHASHSEED='0', OMP_NUM_THREADS='1')
    r = subprocess.run([sys.executable, '-m', 'backend.xc_postseason_publish',
                        '--asof', date.today().isoformat(), '--sims', '5000', '--seasons', which],
                       cwd=BASE, env=env, capture_output=True, text=True)
    print(r.stderr[-600:])
    if r.returncode:
        raise SystemExit('xc_postseason_publish failed')
    return True


def check():
    """Production build and the test suites; nonzero exit on any failure."""
    ok = True
    for cmd, cwd in ((['npx', 'vite', 'build'], UI),
                     ([sys.executable, 'backend/tests/test_parsers.py'], BASE),
                     ([sys.executable, 'backend/tests/test_fiveksport.py'], BASE)):
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
        tail = (r.stdout + r.stderr).strip().splitlines()[-3:]
        print(' '.join(cmd[-1:]), 'OK' if r.returncode == 0 else 'FAILED', '|', ' / '.join(tail))
        ok = ok and r.returncode == 0
    if not ok:
        raise SystemExit(1)
    return ok


def publish(message, yes=False):
    """Commit the data and push. The push deploys the site: GitHub Pages
    rebuilds ui/ on every push to main (.github/workflows/deploy-pages.yml).
    Code changes the agent committed earlier in the run go out with it."""
    if not yes:
        raise SystemExit('publish needs --yes')
    _require_checkout(sync=False)  # commit first, then sync rebases the commit (never stash the run's data)
    subprocess.run(['git', 'add', '--'] + [p for p in PUBLISH_PATHS if os.path.exists(os.path.join(BASE, p))],
                   cwd=BASE, check=True)
    staged = subprocess.run(['git', 'diff', '--cached', '--quiet'], cwd=BASE)
    if staged.returncode:
        subprocess.run(['git', 'commit', '-m', message], cwd=BASE, check=True)
    sync_main()  # takes in pushes made during the run, then pushes
    mark_reported()
    unlock()
    print('pushed; GitHub Pages is deploying (gh run list --workflow deploy-pages.yml)')


def main():
    ap = argparse.ArgumentParser(description='Site update routine (code steps)')
    sub = ap.add_subparsers(dest='cmd', required=True)
    for c in ('plan', 'scrape', 'sources', 'qaqc', 'downstream', 'check', 'mark-reported', 'sync', 'unlock'):
        sub.add_parser(c)
    p = sub.add_parser('publish')
    p.add_argument('--yes', action='store_true')
    p.add_argument('-m', '--message', default=f'data: routine update {date.today().isoformat()}')
    a = ap.parse_args()
    {'plan': plan, 'scrape': scrape, 'sources': sources, 'qaqc': qaqc, 'downstream': downstream, 'check': check,
     'mark-reported': mark_reported, 'sync': sync_main, 'unlock': unlock}.get(a.cmd, lambda: publish(a.message, a.yes))()


if __name__ == '__main__':
    main()
