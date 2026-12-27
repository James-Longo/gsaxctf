// The Postseason Simulator's entry choice (src/postseasonEntries.js).
//
//   npm --prefix ui run check:entries
import test from 'node:test'
import assert from 'node:assert/strict'
import { backToBack, slowAfter, chooseEntries, placePoints, tiePoints, entryKey, relayRunners, applyEntryOverrides, estimateLegSeconds, estimateRelayTime, suggestRelayLineup, mergeCustomRelays } from '../src/postseasonEntries.js'

const INDOOR = ['4x800m Relay', '55m Hurdles', '55m Dash', '1 Mile Run', '400m Dash', '800m Run', '200m Dash', '2 Mile Run', '4x200m Relay',
    'Shot Put', 'Long Jump']
const OUTDOOR = ['4x800m Relay', '100m/110m Hurdles', '100m Dash', '1600m Race Walk', '1600m Run', '4x100m Relay', '400m Dash']
const TABLE = [10, 8, 6, 4, 2, 1]
const ind = (name, event, pts, rank = 1, mark = '') => ({ pvcTeam: 'GSA', athlete_id: name, athlete_name: name, event: `Boys ${event}`, mark, potentialPts: pts, tempRank: rank })
const relay = (event, names, pts) => ({ pvcTeam: 'GSA', athlete_name: names, event: `Boys ${event}`, potentialPts: pts, tempRank: 1, isRelay: true })
const row = (id, date, event, mark) => ({ athlete_id: id, pvcTeam: 'GSA', date: `${date}T12:00:00`, event: `Boys ${event}`, mark })
const events = (entries, name) => entries.filter(e => !e.isRelay && e.athlete_name === name).map(e => e.event.replace('Boys ', '')).sort()
// the 800 field: A's 2:00.00 leads, then 2:02, 2:05, 2:10
const field800 = [ind('B', '800m Run', 8, 2, '2:02.00'), ind('C', '800m Run', 6, 3, '2:05.00'), ind('D', '800m Run', 4, 4, '2:10.00')]
const slow = rows => ({ after: slowAfter(INDOOR, rows, r => r.event), table: () => TABLE })

test('neighbouring running events are back to back', () => {
    assert.ok(backToBack(INDOOR, 'Boys 1 Mile Run', 'Boys 400m Dash'))
    assert.ok(backToBack(INDOOR, 'Girls 800m Run', 'Girls 400m Dash'))
    assert.ok(!backToBack(INDOOR, 'Boys 1 Mile Run', 'Boys 800m Run'))
    assert.ok(!backToBack(INDOOR, 'Boys Shot Put', 'Boys Long Jump'))
    assert.ok(backToBack(OUTDOOR, 'Boys 1600m Run', 'Boys 400m Dash'))   // only a relay between
})

test('short hurdles into the dash and the race walk are not', () => {
    assert.ok(!backToBack(INDOOR, 'Boys 55m Hurdles', 'Boys 55m Dash'))
    assert.ok(!backToBack(OUTDOOR, 'Boys 110m Hurdles', 'Boys 100m Dash'))
    assert.ok(!backToBack(OUTDOOR, 'Girls 1600m Race Walk', 'Girls 1600m Run'))
})

test('the second race is slowed from the best run without the race before', () => {
    const a400 = ind('A', '400m Dash', 10, 1, '52.00'), a800 = ind('A', '800m Run', 10, 1, '2:00.00'), aMile = ind('A', '1 Mile Run', 8, 2, '4:40.00')
    const pct = rows => slowAfter(INDOOR, rows, r => r.event)(a800, a400)
    assert.equal(slowAfter(INDOOR, [], r => r.event)(a800, aMile), null)                     // the 400 is between
    const fresh = [row('A', '2027-01-02', '800m Run', '2:00.00')]
    assert.equal(pct(fresh)[0], a800)
    assert.ok(Math.abs(pct(fresh)[1] - 0.03) < 1e-9)                                         // 3% on the season best
    // best 800 on a day with the 400: 2:02 beats 2:00 slowed 3% (2:03.60)
    const both = [...fresh, row('A', '2027-01-09', '400m Dash', '52.00'), row('A', '2027-01-09', '800m Run', '2:02.00')]
    assert.ok(Math.abs(pct(both)[1] - 2 / 120) < 1e-9)
    // the season best itself run after the 400: nothing added
    assert.equal(pct([row('A', '2027-01-09', '400m Dash', '52.00'), row('A', '2027-01-09', '800m Run', '2:00.00')])[1], 0)
})

test('a back-to-back pair is entered when the slower second race still adds points', () => {
    // 2:00.00 slowed 3% is 2:03.60: second behind B's 2:02.00, 8 points
    const got = chooseEntries([ind('A', '400m Dash', 10, 1, '52.00'), ind('A', '800m Run', 10, 1, '2:00.00'), ...field800], [], 3, slow([]))
    assert.deepEqual(events(got, 'A'), ['400m Dash', '800m Run'])
    const second = got.find(e => e.athlete_name === 'A' && e.event === 'Boys 800m Run')
    assert.equal(second.simMark, '2:03.60')
    assert.equal(second.after, 'Boys 400m Dash')
    assert.equal(second.potentialPts, 8)
    assert.equal(got.find(e => e.athlete_name === 'A' && e.event === 'Boys 400m Dash').slow, undefined)
})

test('and left out when another event is worth as much or the slower race scores nothing', () => {
    // the long jump's 8 points match the slowed 800's 8: no back-to-back pair
    const tie = chooseEntries([ind('A', '55m Dash', 10, 1, '6.80'), ind('A', '400m Dash', 10, 1, '52.00'), ind('A', '800m Run', 10, 1, '2:00.00'),
        ind('A', 'Long Jump', 8, 2, '20-00'), ...field800], [], 3, slow([]))
    assert.deepEqual(events(tie, 'A'), ['400m Dash', '55m Dash', 'Long Jump'])
    // sixth in the 800 by 0.1 s: slowed, seventh and no points
    const deep = [2, 3, 4, 5, 6].map(i => ind(`R${i}`, '800m Run', TABLE[i - 2], i - 1, `2:0${i}.00`))
    const out = chooseEntries([ind('A', '400m Dash', 10, 1, '52.00'), ind('A', '800m Run', 1, 6, '2:06.50'), ...deep,
        ind('R7', '800m Run', 0, 7, '2:06.60')], [], 3, slow([]))
    assert.deepEqual(events(out, 'A'), ['400m Dash'])
})

test('tied marks share the points of the places they fill', () => {
    assert.equal(tiePoints(TABLE, 2), 8)
    assert.equal(tiePoints(TABLE, 2, 2), 7)
    assert.equal(tiePoints(TABLE, 6, 2), 0.5)
    assert.equal(tiePoints(TABLE, 7, 3), 0)
    // the same height from two meets' files ties, whatever its spelling; places after a tie are skipped
    const vault = ['8-0', '7-6', '7-06.00', '7-0', 'NH'].map(mark => ({ mark }))
    assert.deepEqual(placePoints(vault, r => r.mark, TABLE).map(p => [p.rank, p.pts]), [[1, 10], [2, 7], [2, 7], [4, 4], [null, 0]])
    // tied second in the dash (7 points) is worth less than second in the slowed 800 (8)
    const mine = [ind('A', '400m Dash', 10, 1, '52.00'), ind('A', '800m Run', 10, 1, '2:00.00'), ind('A', 'Long Jump', 8, 2, '20-00')]
    const got = chooseEntries([...mine, ind('A', '55m Dash', tiePoints(TABLE, 2, 2), 2, '6.80'), ...field800], [], 3, slow([]))
    assert.deepEqual(events(got, 'A'), ['400m Dash', '800m Run', 'Long Jump'])
    // an 800 best run right after the 400 is kept as it is, and shared with the runner tied with it
    const rows = [row('A', '2027-01-09', '400m Dash', '52.00'), row('A', '2027-01-09', '800m Run', '2:02.00')]
    const kept = chooseEntries([ind('A', '400m Dash', 10, 1, '52.00'), ind('A', '800m Run', 9, 1, '2:02.00'), ...field800], [], 3, slow(rows))
    assert.equal(kept.find(e => e.athlete_name === 'A' && e.event === 'Boys 800m Run').potentialPts, 9)
})

test('the event limit counts relay legs, and a leg next to an individual event stands', () => {
    const got = chooseEntries([ind('A', '2 Mile Run', 10), ind('A', '1 Mile Run', 8), ind('A', 'Long Jump', 1, 6)],
        [relay('4x200m Relay', 'A, B, C, D', 6)], 3)
    assert.deepEqual(events(got, 'A'), ['1 Mile Run', '2 Mile Run'])
    assert.equal(got.filter(e => e.isRelay).length, 1)
})

test('a relay a runner has no room for does not run', () => {
    const got = chooseEntries([ind('A', '55m Dash', 10), ind('A', '200m Dash', 10), ind('A', 'Long Jump', 10), ind('B', '55m Dash', 0, 9)],
        [relay('4x200m Relay', 'A, B, C, D', 2)], 3)
    assert.equal(got.filter(e => e.isRelay).length, 0)
    assert.deepEqual(events(got, 'A'), ['200m Dash', '55m Dash', 'Long Jump'])
    assert.deepEqual(events(got, 'B'), ['55m Dash'])
})

test('applyEntryOverrides scratches and adds individual entries and recomputes back-to-back slowdowns', () => {
    const a400 = ind('A', '400m Dash', 10, 1, '52.00')
    const a800 = ind('A', '800m Run', 10, 1, '2:00.00')
    const aLJ = ind('A', 'Long Jump', 8, 2, '20-00')
    const a55 = ind('A', '55m Dash', 10, 1, '6.80')
    const allInd = [a55, a400, a800, aLJ, ...field800]
    const opts = slow([])
    // Baseline leaves out the 800 because LJ matches the slowed 800's 8 points
    const base = chooseEntries(allInd, [], 3, opts)
    assert.deepEqual(events(base, 'A'), ['400m Dash', '55m Dash', 'Long Jump'])
    // Empty overrides returns baseline unchanged
    assert.equal(applyEntryOverrides(allInd, [], base, {}, opts), base)
    // Force 800 in while keeping 400 -> 800 gets back-to-back slowdown
    const added = applyEntryOverrides(allInd, [], base, { [entryKey(a800)]: true, [entryKey(aLJ)]: false }, opts)
    assert.deepEqual(events(added, 'A'), ['400m Dash', '55m Dash', '800m Run'])
    const added800 = added.find(e => e.athlete_name === 'A' && e.event === 'Boys 800m Run')
    assert.equal(added800.simMark, '2:03.60')
    assert.equal(added800.after, 'Boys 400m Dash')
    // Now also scratch the 400 -> 800 runs fresh with no slowdown
    const fresh800 = applyEntryOverrides(allInd, [], base, { [entryKey(a800)]: true, [entryKey(a400)]: false }, opts)
    assert.deepEqual(events(fresh800, 'A'), ['55m Dash', '800m Run', 'Long Jump'])
    const unSlowed = fresh800.find(e => e.athlete_name === 'A' && e.event === 'Boys 800m Run')
    assert.equal(unSlowed.slow, undefined)
    assert.equal(unSlowed.simMark, undefined)
})

test('applyEntryOverrides toggles relays and parses relayRunners cleanly', () => {
    assert.deepEqual(relayRunners(relay('4x200m Relay', 'A, B, C, D', 6)), ['A', 'B', 'C', 'D'])
    assert.deepEqual(relayRunners(relay('4x200m Relay', 'Orono High School', 6)), [])
    const allInd = [ind('A', '55m Dash', 10), ind('A', '200m Dash', 10), ind('A', 'Long Jump', 10), ind('B', '55m Dash', 0, 9)]
    const r = relay('4x200m Relay', 'A, B, C, D', 2)
    const base = chooseEntries(allInd, [r], 3)
    assert.equal(base.filter(e => e.isRelay).length, 0)
    // Force dropped relay back in
    const withRelay = applyEntryOverrides(allInd, [r], base, { [entryKey(r)]: true })
    assert.equal(withRelay.filter(e => e.isRelay).length, 1)
    // Force an active relay out
    const r2 = relay('4x800m Relay', 'B, C, D, E', 8)
    const base2 = chooseEntries(allInd, [r2], 3)
    assert.equal(base2.filter(e => e.isRelay).length, 1)
    const withoutRelay = applyEntryOverrides(allInd, [r2], base2, { [entryKey(r2)]: false })
    assert.equal(withoutRelay.filter(e => e.isRelay).length, 0)
})

test('relay time estimation, lineup suggestion, and custom relay merge work for unrecorded and edited relays', () => {
    const marks = {
        A: { '800m Run': '2:10.00', '200m Dash': '24.00' },
        B: { '800m Run': '2:15.00', '200m Dash': '25.00' },
        C: { '800m Run': '2:20.00', '400m Dash': '56.00' },
        D: { '800m Run': '2:25.00', '200m Dash': '26.50' },
        E: { '800m Run': '2:40.00', '200m Dash': '27.00' },
    }
    assert.equal(estimateLegSeconds('Boys 4x800m Relay', marks.A), 130)
    const est = estimateRelayTime('Boys 4x800m Relay', ['A', 'B', 'C', 'D'], marks)
    assert.equal(est.mark, '9:10.00')
    // Suggest lineup prefers athletes under the event limit
    const sug = suggestRelayLineup('Boys 4x800m Relay', ['A', 'B', 'C', 'D', 'E'], marks, { A: 3 }, 3)
    assert.deepEqual(sug.runners, ['B', 'C', 'D', 'E'])
    assert.equal(sug.mark, '9:40.00')
    // Merge a brand-new relay into an empty relay list
    const key = 'rel|GSA|Boys 4x800m Relay'
    const merged = mergeCustomRelays([], {
        [key]: { team: 'GSA', event: 'Boys 4x800m Relay', runners: ['A', 'B', 'C', 'D'], mark: '9:10.00', active: true }
    }, {}, { season: 'Indoor', year: '2027' })
    assert.equal(merged.relays.length, 1)
    assert.equal(merged.relays[0].mark, '9:10.00')
    assert.equal(merged.relays[0].athlete_name, 'A, B, C, D')
    assert.equal(merged.overrides[key], true)
    const finalEntries = applyEntryOverrides([], merged.relays, [], merged.overrides)
    assert.equal(finalEntries.length, 1)
    assert.equal(finalEntries[0].isCustomRelay, true)
})
