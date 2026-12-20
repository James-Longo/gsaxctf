// The Postseason Simulator's entry choice (src/postseasonEntries.js).
//
//   npm --prefix ui run check:entries
import test from 'node:test'
import assert from 'node:assert/strict'
import { backToBack, meetDoubles, chooseEntries } from '../src/postseasonEntries.js'

const INDOOR = ['4x800m Relay', '55m Hurdles', '55m Dash', '1 Mile Run', '400m Dash', '800m Run', '200m Dash', '2 Mile Run', '4x200m Relay',
    'Shot Put', 'Long Jump']
const OUTDOOR = ['4x800m Relay', '100m/110m Hurdles', '100m Dash', '1600m Race Walk', '1600m Run', '4x100m Relay', '400m Dash']
const clash = (a, b) => backToBack(INDOOR, a.event, b.event)
const ind = (name, event, pts, rank = 1) => ({ pvcTeam: 'GSA', athlete_name: name, event: `Boys ${event}`, potentialPts: pts, tempRank: rank })
const relay = (event, names, pts) => ({ pvcTeam: 'GSA', athlete_name: names, event: `Boys ${event}`, potentialPts: pts, tempRank: 1, isRelay: true })
const events = (entries, name) => entries.filter(e => !e.isRelay && e.athlete_name === name).map(e => e.event.replace('Boys ', '')).sort()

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

test('a back-to-back pair stands for an athlete who ran it at two meets', () => {
    const row = (id, date, event) => ({ athlete_id: id, pvcTeam: 'GSA', date: `${date}T12:00:00`, event: `Boys ${event}` })
    const doubled = meetDoubles([row('a', '2027-01-02', '400m Dash'), row('a', '2027-01-02', '800m Run'),
        row('a', '2027-01-09', '800m Run'), row('a', '2027-01-09', '400m Dash'),
        row('b', '2027-01-02', '400m Dash'), row('b', '2027-01-02', '800m Run'), row('b', '2027-01-09', '800m Run')], r => r.event)
    const rule = (x, y) => clash(x, y) && doubled(x, y) < 2
    const entries = id => [{ ...ind(id, '400m Dash', 10), athlete_id: id }, { ...ind(id, '800m Run', 8), athlete_id: id }]
    assert.equal(doubled(...entries('a')), 2)
    assert.equal(doubled(...entries('b')), 1)
    assert.deepEqual(events(chooseEntries(entries('a'), [], 3, rule), 'a'), ['400m Dash', '800m Run'])
    assert.deepEqual(events(chooseEntries(entries('b'), [], 3, rule), 'b'), ['400m Dash'])
})

test('an athlete gets the best set with no back-to-back pair', () => {
    // the 400 alone is worth less than the mile and the 800 it sits between
    const got = chooseEntries([ind('A', '400m Dash', 10), ind('A', '1 Mile Run', 8), ind('A', '800m Run', 8), ind('A', 'Shot Put', 0, 9)], [], 3, clash)
    assert.deepEqual(events(got, 'A'), ['1 Mile Run', '800m Run', 'Shot Put'])
})

test('the event limit counts relay legs, and a leg next to an individual event stands', () => {
    const got = chooseEntries([ind('A', '2 Mile Run', 10), ind('A', '1 Mile Run', 8), ind('A', 'Long Jump', 1, 6)],
        [relay('4x200m Relay', 'A, B, C, D', 6)], 3, clash)
    assert.deepEqual(events(got, 'A'), ['1 Mile Run', '2 Mile Run'])
    assert.equal(got.filter(e => e.isRelay).length, 1)
})

test('a relay a runner has no room for does not run', () => {
    const got = chooseEntries([ind('A', '55m Dash', 10), ind('A', '200m Dash', 10), ind('A', 'Long Jump', 10), ind('B', '55m Dash', 0, 9)],
        [relay('4x200m Relay', 'A, B, C, D', 2)], 3, clash)
    assert.equal(got.filter(e => e.isRelay).length, 0)
    assert.deepEqual(events(got, 'A'), ['200m Dash', '55m Dash', 'Long Jump'])
    assert.deepEqual(events(got, 'B'), ['55m Dash'])
})
