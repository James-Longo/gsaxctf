// Season Performance List ordering, deduplication, and tie ranking (src/seasonPerfList.js).
//
//   npm --prefix ui run check:perf-list
import test from 'node:test'
import assert from 'node:assert/strict'
import { buildTrackPerformanceList, buildSummerPerformanceList, assignTieRanks } from '../src/seasonPerfList.js'
import { getPVCSchools, getStateSchools, schoolOf } from '../src/trackCompetitions.js'

const perf = (over) => ({
    athlete_id: 'a1',
    athlete_name: 'Alice Runner',
    team: 'George Stevens Academy',
    year: '2026',
    season: 'Outdoor',
    event: 'Girls 100 Meter Dash',
    mark: '12.80',
    date: '2026-05-01T12:00:00',
    meet_name: 'PVC Meet 1',
    grade: '11',
    ...over,
})

test('assignTieRanks shares ranks for equal marks and skips subsequent places', () => {
    const ranked = assignTieRanks([
        { name: 'A', value: 12.1 },
        { name: 'B', value: 12.5 },
        { name: 'C', value: 12.5 },
        { name: 'D', value: 12.9 },
    ])
    assert.deepEqual(ranked.map(r => r.rank), [1, 2, 2, 4])
})

test('keeps every athlete in every event with no event-limit drops and picks season best', () => {
    // One athlete runs 6 different events in one outdoor season (exceeds the 4-event sim limit)
    // and runs 100m Dash twice; she must appear once in every event with her best mark.
    const rows = [
        perf({ event: 'Girls 100 Meter Dash', mark: '13.10', date: '2026-04-20T12:00:00', meet_name: 'Meet 1' }),
        perf({ event: 'Girls 100 Meter Dash', mark: '12.65', date: '2026-05-10T12:00:00', meet_name: 'Meet 2' }),
        perf({ event: 'Girls 200 Meter Dash', mark: '26.40' }),
        perf({ event: 'Girls 400 Meter Dash', mark: '1:01.20' }),
        perf({ event: 'Girls 800 Meter Run', mark: '2:28.50' }),
        perf({ event: 'Girls Long Jump', mark: '16-02.50' }),
        perf({ event: 'Girls Long Jump', mark: '16-08.00', date: '2026-05-15T12:00:00', meet_name: 'PVC Champs' }),
        perf({ event: 'Girls High Jump', mark: '5-00.00' }),
        // Invalid marks must be ignored
        perf({ athlete_id: 'a2', athlete_name: 'Beth', event: 'Girls 100 Meter Dash', mark: 'DNF' }),
        perf({ athlete_id: 'a3', athlete_name: 'Cara', event: 'Girls High Jump', mark: 'NH' }),
    ]

    const lists = buildTrackPerformanceList(rows, {
        year: '2026',
        season: 'Outdoor',
        gender: 'Girls',
        activeSchools: getPVCSchools('2026', 'Outdoor'),
    })

    assert.equal(lists.length, 6)
    // Maine outdoor championship meet order: 100m, 400m, 800m, 200m, HJ, LJ
    assert.deepEqual(
        lists.map(g => g.baseName),
        ['100m Dash', '400m Dash', '800m Run', '200m Dash', 'High Jump', 'Long Jump']
    )

    const dash = lists.find(g => g.baseName === '100m Dash')
    assert.equal(dash.entries.length, 1)
    assert.equal(dash.entries[0].mark, '12.65')
    assert.equal(dash.entries[0].meet, 'Meet 2')

    const lj = lists.find(g => g.baseName === 'Long Jump')
    assert.equal(lj.entries.length, 1)
    assert.equal(lj.entries[0].mark, '16-08.00')
    assert.equal(lj.entries[0].meet, 'PVC Champs')
})

test('field events sort descending, track events ascending, and equivalent distance spellings tie', () => {
    const rows = [
        perf({ athlete_id: 'a1', athlete_name: 'A', event: 'Boys High Jump', mark: '5-8' }),
        perf({ athlete_id: 'a2', athlete_name: 'B', event: 'Boys High Jump', mark: '5-08.00' }),
        perf({ athlete_id: 'a3', athlete_name: 'C', event: 'Boys High Jump', mark: '6-00.00' }),
        perf({ athlete_id: 'a4', athlete_name: 'D', event: 'Boys High Jump', mark: '5-06.00' }),
        perf({ athlete_id: 'a1', athlete_name: 'A', event: 'Boys 1 Mile Run', season: 'Indoor', mark: '4:45.00' }),
        perf({ athlete_id: 'a2', athlete_name: 'B', event: 'Boys 1 Mile Run', season: 'Indoor', mark: '4:32.10' }),
    ]

    const outdoor = buildTrackPerformanceList(rows, { year: '2026', season: 'Outdoor', gender: 'Boys' })
    assert.deepEqual(
        outdoor[0].entries.map(e => [e.rank, e.name]),
        [[1, 'C'], [2, 'A'], [2, 'B'], [4, 'D']]
    )

    const indoor = buildTrackPerformanceList(rows, { year: '2026', season: 'Indoor', gender: 'Boys' })
    assert.deepEqual(
        indoor[0].entries.map(e => [e.rank, e.name]),
        [[1, 'B'], [2, 'A']]
    )
})

test('relays deduplicate per school, preferring named legs on ties, and exclude team entries in field events', () => {
    const rows = [
        perf({ athlete_id: 'r1', athlete_name: 'George Stevens Academy Relay', event: 'Boys 4x200 Meter Relay', season: 'Indoor', mark: '1:40.00', date: '2026-01-10' }),
        perf({ athlete_id: 'r2', athlete_name: 'A, B, C, D', event: 'Boys 4x200 Meter Relay', season: 'Indoor', mark: '1:40.00', date: '2026-01-17' }),
        perf({ athlete_id: 'r3', athlete_name: 'E, F, G, H', team: 'Orono High School', event: 'Boys 4x200 Meter Relay', season: 'Indoor', mark: '1:38.50', date: '2026-01-24' }),
        // Team total entry in an individual field event must be excluded
        perf({ athlete_id: 't1', athlete_name: 'GSA A', event: 'Boys Shot Put', season: 'Indoor', mark: '120-00' }),
        perf({ athlete_id: 'p1', athlete_name: 'Sam Thrower', event: 'Boys Shot Put', season: 'Indoor', mark: '42-05.50' }),
    ]

    const lists = buildTrackPerformanceList(rows, {
        year: '2026',
        season: 'Indoor',
        gender: 'Boys',
        activeSchools: getPVCSchools('2026', 'Indoor'),
    })

    const relay = lists.find(g => g.baseName === '4x200m Relay')
    assert.equal(relay.entries.length, 2)
    assert.equal(relay.entries[0].team, 'Orono High School')
    assert.equal(relay.entries[1].name, 'A, B, C, D')

    const sp = lists.find(g => g.baseName === 'Shot Put')
    assert.equal(sp.entries.length, 1)
    assert.equal(sp.entries[0].name, 'Sam Thrower')
})

test('middle schools are excluded from Everyone when teamLevel is provided, and Indoor state fallback includes Class B schools', () => {
    const rows = [
        perf({ athlete_id: 'hs1', athlete_name: 'HS Thrower', team: 'George Stevens Academy', event: 'Boys Shot Put', mark: '41-00' }),
        perf({ athlete_id: 'ms1', athlete_name: 'MS Thrower', team: 'Bath Middle School', event: 'Boys Shot Put', mark: '45-00' }),
    ]
    const lists = buildTrackPerformanceList(rows, {
        year: '2026',
        season: 'Outdoor',
        gender: 'Boys',
        activeSchools: null,
        teamLevel: { 'George Stevens Academy': 'hs', 'Bath Middle School': 'ms' },
    })
    assert.equal(lists[0].entries.length, 1)
    assert.equal(lists[0].entries[0].name, 'HS Thrower')

    const indoorB = getStateSchools('2027', 'Indoor', 'George Stevens Academy')
    assert.equal(schoolOf('Mount Desert Island High School', indoorB), 'Mount Desert Island High School')
    assert.equal(schoolOf('Greely High School', indoorB), 'Greely High School')
    assert.equal(schoolOf('Bangor High School', indoorB), null) // Class A
})

test('buildSummerPerformanceList ranks season bests per age group and event with ties', () => {
    const rows = [
        { year: '2026', gender: 'Girls', club: 'Blue Hill Peninsula', age_group: '11-12', event: '100m Dash', rid: 'r1', name: 'Kid A', mark: '14.20', value: 14.2, date: '2026-07-05', meetName: 'Meet 1', url: '' },
        { year: '2026', gender: 'Girls', club: 'Blue Hill Peninsula', age_group: '11-12', event: '100m Dash', rid: 'r1', name: 'Kid A', mark: '13.90', value: 13.9, date: '2026-07-12', meetName: 'Meet 2', url: '' },
        { year: '2026', gender: 'Girls', club: 'Orono Track Club', age_group: '11-12', event: '100m Dash', rid: 'r2', name: 'Kid B', mark: '13.90', value: 13.9, date: '2026-07-19', meetName: 'Meet 3', url: '' },
        { year: '2026', gender: 'Girls', club: 'Orono Track Club', age_group: '11-12', event: 'Long Jump', rid: 'r2', name: 'Kid B', mark: '12-06.00', value: 3.81, date: '2026-07-12', meetName: 'Meet 2', url: '' },
        { year: '2026', gender: 'Girls', club: 'Blue Hill Peninsula', age_group: '11-12', event: 'Long Jump', rid: 'r1', name: 'Kid A', mark: '13-01.00', value: 3.99, date: '2026-07-12', meetName: 'Meet 2', url: '' },
        { year: '2025', gender: 'Girls', club: 'Blue Hill Peninsula', age_group: '11-12', event: '100m Dash', rid: 'r1', name: 'Kid A', mark: '13.50', value: 13.5, date: '2025-07-12', meetName: 'Old Meet', url: '' },
    ]
    const groups = buildSummerPerformanceList(rows, { year: '2026', gender: 'Girls', club: 'All' })
    assert.equal(groups.length, 2)
    assert.equal(groups[0].event, '100m Dash')
    assert.deepEqual(groups[0].entries.map(e => [e.rank, e.name, e.mark]), [
        [1, 'Kid A', '13.90'],
        [1, 'Kid B', '13.90'],
    ])
    assert.equal(groups[1].event, 'Long Jump')
    assert.deepEqual(groups[1].entries.map(e => [e.rank, e.name]), [
        [1, 'Kid A'],
        [2, 'Kid B'],
    ])
})
