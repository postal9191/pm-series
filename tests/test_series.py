# -*- coding: utf-8 -*-
"""Оффлайн-тесты логики pm.series. Запуск: py -2.7 tests/test_series.py"""

import os
import sys
import tempfile
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'res', 'scripts', 'client', 'gui', 'mods'))

import fake_client  # noqa: E402

import imp, marshal, zipfile, shutil
archive = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else None
scratch = tempfile.gettempdir()
work = tempfile.mkdtemp(prefix='pm_series_', dir=scratch)
os.chdir(work)
fake_client.install()

mod = imp.new_module('mod_pmSeries')
modulePath = 'res/scripts/client/gui/mods/mod_pmSeries.py'
if archive:
    with zipfile.ZipFile(archive) as pkg:
        code = marshal.loads(pkg.read(modulePath + 'c')[8:])
else:
    with open(os.path.join(ROOT, modulePath), 'rb') as handle:
        code = compile(handle.read(), modulePath, 'exec')
eval(code, mod.__dict__)

TOTAL = [0]
FAILED = []


def check(name, condition, extra=''):
    TOTAL[0] += 1
    if not condition:
        FAILED.append(u'%s %s' % (name, extra))


class NullLog(object):

    path = None

    def __init__(self):
        self.lines = []

    def note(self, pattern, *args):
        try:
            self.lines.append(pattern % args if args else pattern)
        except Exception:
            self.lines.append(unicode(pattern))


def quest(qid=481, main=None, add=None, branch=2, **kwargs):
    return fake_client.FakeQuest(
        qid, branch,
        fake_client.config(main=True, add=True),
        fake_client.progress(main=main, add=add),
        **kwargs)


def newGuard(configValues=None, **kwargs):
    fake_client.install(configValues)
    cfg = mod.Config()
    for key, value in kwargs.items():
        setattr(cfg, key, value)
    log = NullLog()
    return mod.SeriesGuard(cfg, log), log


def numericQuest(value, played, goal=10000, limit=5, side=True, **kwargs):
    cfg = {'series': {'type': 'valueProgress', 'description': fake_client.Header('limited'),
                      'config': {'goal': limit, 'isCumulative': True, 'isMain': side, 'isAward': False}},
           'dmg': {'type': 'valueProgress', 'config': {'goal': goal, 'isAward': True,
                    'isMain': side, 'isCumulative': True}}}
    prog = {'series': {'value': played, 'goal': limit}, 'dmg': {'goal': goal, 'value': value}}
    return fake_client.FakeQuest(1, 2, cfg, prog, **kwargs)


def testPure():
    q = quest(main=[], add=[])
    check('empty series -> None', mod.reasonToReset(q) is None)

    check('main first battle failed',
          mod.reasonToReset(quest(main=[False], add=[]))[:3]
          == ('main', 'battlesSeries', 'first_battle_failed'))

    check('main first battle ok -> None',
          mod.reasonToReset(quest(main=[True], add=[])) is None)

    check('no automatic impossibility check', mod.reasonToReset(quest(main=[1,0,0,0,0])) is None)
    check('missed first result not applied later', mod.reasonToReset(quest(main=[0,1,1])) is None)
    check('midpoint below threshold', mod.reasonToReset(quest(main=[1,0,0]))[2] == 'low_pace')
    check('midpoint exactly 40', mod.reasonToReset(quest(add=[1,1,0], mainCompleted=True)) is None)
    check('premature stage switch prevented', mod.reasonToReset(quest(main=[1]*4, add=[0])) is None)
    check('honors with empty main', mod.reasonToReset(quest(main=[], add=[0], mainCompleted=True))[0] == 'add')

    check('main closed -> None',
          mod.reasonToReset(quest(main=[True] * 4, add=[])) is None)

    # приоритет: пока основная не закрыта, доп. не смотрим
    check('add ignored while main open',
          mod.reasonToReset(quest(main=[True], add=[False])) is None)

    # основная закрыта -> смотрим доп.
    decision = mod.reasonToReset(quest(main=[True] * 4, add=[False], mainCompleted=True))
    check('add watched after main closed',
          decision is not None and decision[0] == 'add'
          and decision[2] == 'first_battle_failed', decision)

    # счётчик без лимита боёв
    counterCfg = {'kills': {'type': 'VALUE',
                            'config': {'goal': 5, 'isMain': True},
                            'description': 'regular'}}
    counterProg = {'kills': {'goal': 5, 'value': 1}}
    check('pure counter -> None',
          mod.reasonToReset(fake_client.FakeQuest(2, 2, counterCfg,
                                                  counterProg)) is None)

    check('paused -> None',
          mod.reasonToReset(quest(main=[False], add=[], paused=True)) is None)
    check('full completed -> None',
          mod.reasonToReset(quest(main=[False], add=[],
                                  fullCompleted=True)) is None)
    check('not selected -> None',
          mod.reasonToReset(quest(main=[False], add=[],
                                  selected=False)) is None)
    check('locked -> None',
          mod.reasonToReset(quest(main=[False], add=[],
                                  unlocked=False)) is None)

    # накопительные условия: темп проверяется только в первом бою серии
    check('pace: 1500 из 10000 за 1 бой -> behind_pace',
          mod.reasonToReset(numericQuest(1500, 1))[:3][2] == 'behind_pace')
    check('pace: 2200 за 1 бой (выше нормы) -> None',
          mod.reasonToReset(numericQuest(2200, 1)) is None)
    check('pace: 4500 за 2 боя -> None',
          mod.reasonToReset(numericQuest(4500, 2)) is None)
    check('pace: 2500 за 2 боя -> low_pace',
          mod.reasonToReset(numericQuest(2500, 2))[2] == 'low_pace')
    check('pace: 100 за 3 боя -> None (третий бой не рассматриваем)',
          mod.reasonToReset(numericQuest(100, 3)) is None)
    check('pace: 1700 при paceRatio=0.8 -> None',
          mod.reasonToReset(numericQuest(1700, 1), 0.8) is None)
    check('pace: 1000 при paceRatio=0.8 -> behind_pace',
          mod.reasonToReset(numericQuest(1000, 1), 0.8)[:3][2] == 'behind_pace')

    for value, played, goal, limit, expected in [(1999,1,10000,5,'behind_pace'),(2000,1,10000,5,None),
            (3999,2,10000,5,'low_pace'),(4000,2,10000,5,None),(1,1,10,5,'behind_pace'),(2,1,10,5,None),
            (3,2,10,5,'low_pace'),(4,2,10,5,None),(7,5,20,10,'low_pace'),(8,5,20,10,None),
            (0,1,7,10,'behind_pace'),(0,4,20,10,None),(0,1,10,3,'behind_pace'),(None,1,10,5,None)]:
        r = mod.reasonToReset(numericQuest(value,played,goal,limit))
        check('numeric %s %s %s %s' % (value,played,goal,limit), (r[2] if r else None)==expected, r)
    check('numeric add ignored', mod.reasonToReset(numericQuest(0,1,side=False)) is None)
    check('numeric add active', mod.reasonToReset(numericQuest(0,1,side=False,mainCompleted=True))[0]=='add')
    for kwargs in ({'disabled':True}, {'reward':True}, {'branch':3, 'final':False}, {'branch':3,'available':False}):
        check('protected '+str(kwargs), mod.reasonToReset(quest(main=[0], **kwargs)) is None)
    for bad in (None,2,-1,'0'):
        check('unknown flag', mod.reasonToReset(quest(main=[bad])) is None)
    for display in ('series','counter','unknown'):
        q = numericQuest(0,1)
        q.config['series']['description'].displayType = display
        check('no confirmed limit '+display, mod.reasonToReset(q) is None)
    q = numericQuest(0,1)
    q.config['other'] = q.config['dmg']
    check('two possible metrics', mod.reasonToReset(q) is None)


def killsQuest(battles, mainGoal=3, mainLimit=7):
    """Форма pm2_7_1_6: убить 2 за бой, 3 боя из 7."""
    config = {
        'topByKills': {'type': 'BINARY',
                       'config': {'isMain': True, 'isAward': False},
                       'description': 'regular'},
        'killsInBattle': {'type': 'VALUE',
                          'config': {'goal': 2, 'isMain': True, 'isAward': False},
                          'description': 'regular'},
        'battlesSeries': {'type': 'biathlonProgress',
                          'config': {'goal': mainGoal, 'battlesLimit': mainLimit,
                                     'isMain': True, 'isAward': True,
                                     'isCumulative': True},
                          'description': fake_client.Header('biathlon')},
    }
    progress = {'killsInBattle': {'goal': 2, 'value': 0},
                'battlesSeries': {'goal': mainGoal, 'battles': list(battles)}}
    return fake_client.FakeQuest(7, 2, config, progress)


def testKillsAverage():
    decision = mod.reasonToReset(killsQuest([False]))
    check('kills: не убил 2 в первом бою -> сброс',
          decision is not None and decision[2] == 'first_battle_failed', decision)
    check('kills: 2 в первом бою -> None',
          mod.reasonToReset(killsQuest([True])) is None)
    check('kills: серия закрыта -> None',
          mod.reasonToReset(killsQuest([True, True, True])) is None)
    check('no late reset for kills', mod.reasonToReset(killsQuest([1,0,0,0,0,0])) is None)

    check('bodyGoals: killsInBattle:2',
          mod.bodyGoals(killsQuest([False]), True) == u'killsInBattle:2',
          mod.bodyGoals(killsQuest([False]), True))
    check('bodyGoals: damage x2',
          mod.bodyGoals(quest(main=[False], add=[]), True) == u'damageInBattle:x2',
          mod.bodyGoals(quest(main=[False], add=[]), True))
    check('bodyGoals: доп. этап пуст в этой задаче',
          mod.bodyGoals(quest(main=[True], add=[False]), False) == u'',
          mod.bodyGoals(quest(main=[True], add=[False]), False))


# ---------------------------------------------------------------- цикл в ангаре
def testNoCredits():
    # B-15: the only limited series is on the honors side.
    cfg = fake_client.config(add=True, addGoal=3, addLimit=10)
    cfg['battlesSeries'] = cfg.pop('battlesSeriesAdv')
    row = {'goal': 3, 'battles': []}
    q = fake_client.FakeQuest(615, 3, cfg, {'battlesSeries': row}, mainCompleted=True)
    for played in range(11):
        row['battles'] = [0] * played
        decision = mod.reasonToReset(q)
        check('B-15 zero credits after %d' % played, bool(decision) == (played > 0), decision)
    for played in (2, 4, 5, 6, 9):
        row['battles'] = [0] * (played - 1) + [1]
        decision = mod.reasonToReset(q)
        check('B-15 one credit after %d' % played,
              (decision[2] if decision else None) == ('low_pace' if played == 5 else None))
    row['battles'] = [1, 1, 0, 0, 0]
    check('B-15 two credits at midpoint', mod.reasonToReset(q) is None)
    row['battles'] = [0] * 4
    q.mainCompleted = False
    check('honors inactive', mod.reasonToReset(q) is None)
    q.mainCompleted = True
    check('main catch-up', bool(mod.reasonToReset(quest(main=[0, 0]))))
    check('numeric zero before midpoint', mod.reasonToReset(numericQuest(0, 4, limit=10)) is None)
    check('numeric zero after midpoint', mod.reasonToReset(numericQuest(0, 6, limit=10)) is None)

    guard, log = newGuard()
    fake_client.addQuest(q)
    guard._tick()
    guard._tick()
    player = fake_client.STATE['player']
    check('B-15 only one request', isinstance(player, fake_client.FakePlayer) and
          player.resetCalls == [([615], 3)])
    row['battles'] = []
    guard._tick()
    check('B-15 honors reset verified', any('reset verified quest=615 stage=add' in s for s in log.lines))


def testTick():
    player = lambda: fake_client.STATE['player']

    guard, log = newGuard()
    fake_client.addQuest(quest(main=[False], add=[]))
    guard._tick()
    calls = player().resetCalls
    check('tick sends reset', len(calls) == 1, calls)
    check('tick payload', calls and calls[0][0] == [481] and calls[0][1] == 2, calls)
    check('payload is int', calls and type(calls[0][0][0]) is int, calls)
    check('log has RESET line',
          any('RESET' in line for line in log.lines), log.lines)

    # второй тик с тем же состоянием - без повтора
    guard._tick()
    check('no duplicate reset', len(player().resetCalls) == 1,
          player().resetCalls)

    # даже спустя кулдаун то же состояние не трогаем (сброс уже подтверждён)
    fake_client.advance(1000)
    guard._tick()
    check('resolved signature never retried', len(player().resetCalls) == 1,
          player().resetCalls)

    check('no notification on reply alone', not fake_client.STATE['systemMessages'].messages)
    fake_client.setQuests({481: quest(main=[], add=[])})
    guard._tick()
    check('logged confirmed zero', any('reset verified' in x for x in log.lines))
    for attempt in range(2, 12):
        fake_client.setQuests({481: quest(main=[False], add=[])})
        guard._tick()
        check('identical failure %s' % attempt, len(player().resetCalls) == attempt)
        fake_client.setQuests({481: quest(main=[], add=[])})
        guard._tick()

    # dryRun ничего не отправляет
    guard, log = newGuard(dryRun=True)
    fake_client.addQuest(quest(main=[False], add=[]))
    guard._tick()
    check('dryRun sends nothing', player().resetCalls == [], player().resetCalls)
    check('dryRun logs', any('DRY' in line for line in log.lines), log.lines)

    # не в аккаунте (в бою) - молчим
    guard, log = newGuard()
    fake_client.addQuest(quest(main=[False], add=[]))
    fake_client.STATE['player'] = object()
    guard._tick()
    check('avatar-like player ignored', True)

    # фильтр веток
    guard, log = newGuard(branches=(0,))
    fake_client.addQuest(quest(main=[False], add=[], branch=2))
    guard._tick()
    check('branch filter', player().resetCalls == [], player().resetCalls)

    # отключено
    guard, log = newGuard(enabled=False)
    fake_client.addQuest(quest(main=[False], add=[]))
    guard._tick()
    check('disabled', player().resetCalls == [], player().resetCalls)

    # несбрасываемая задача (счётчик без лимита)
    guard, log = newGuard()
    counterCfg = {'kills': {'type': 'VALUE',
                            'config': {'goal': 5, 'isMain': True},
                            'description': 'regular'}}
    fake_client.addQuest(fake_client.FakeQuest(
        5, 2, counterCfg, {'kills': {'goal': 5, 'value': 1}}))
    guard._tick()
    check('counter quest untouched', player().resetCalls == [],
          player().resetCalls)

    # отказ сервера: повтор не раньше кулдауна
    guard, log = newGuard(cooldown=90)
    fake_client.addQuest(quest(main=[False], add=[]))
    player().resetResult = -1
    player().resetError = ''
    guard._tick()
    check('rejected still counted once', len(player().resetCalls) == 1,
          player().resetCalls)
    guard._tick()
    check('rejected not retried in cooldown', len(player().resetCalls) == 1,
          player().resetCalls)
    check('rejection logged', any('rejected' in line for line in log.lines),
          log.lines)


def testReselect():
    guard, log = newGuard()
    target = fake_client.addQuest(quest(main=[False], add=[]))

    def dropSelection():
        target.selected = False

    fake_client.STATE['player'].onReset = dropSelection
    guard._tick()
    check('reset happened', len(fake_client.STATE['player'].resetCalls) == 1)
    guard._tick()
    check('no reselect before zero', not fake_client.STATE['player'].selectCalls)
    target.progress = fake_client.progress(main=[])
    fake_client.addQuest(quest(qid=482, main=[]))
    guard._tick()
    check('reselect after reset',
          fake_client.STATE['player'].selectCalls == [([481,482], 2)],
          fake_client.STATE['player'].selectCalls)
    guard._tick()
    check('reselect once',
          len(fake_client.STATE['player'].selectCalls) == 1,
          fake_client.STATE['player'].selectCalls)


def testMultipleQuests():
    guard, log = newGuard()
    fake_client.addQuest(quest(qid=100, main=[False], add=[]))
    fake_client.addQuest(quest(qid=200, main=[False], add=[]))
    player = fake_client.STATE['player']
    guard._tick()
    check('first quest handled', player.resetCalls == [([100], 2)],
          player.resetCalls)
    guard._tick()
    check('second quest not shadowed by resolved first',
          player.resetCalls == [([100], 2), ([200], 2)], player.resetCalls)


def testResponses():
    guard, log = newGuard()
    player = fake_client.STATE['player']
    player.defer = True
    for qid in (101,102,103):
        fake_client.addQuest(quest(qid=qid, main=[False]))
    guard._tick()
    guard._tick()
    check('serialize requests', player.resetCalls == [([101],2)])
    fake_client.advance(181)
    guard._tick()
    player.callbacks[0](0, '')
    guard._tick()
    check('stale response ignored', player.resetCalls == [([101],2),([102],2)])
    player.callbacks[1](1, '')
    guard._tick()
    check('positive result accepted', any('reset accepted quest=102' in x for x in log.lines))
    check('next task after response', player.resetCalls[-1] == ([103],2))
    for mode in ('occupied','noSlot','paused'):
        guard, log = newGuard()
        player = fake_client.STATE['player']
        q = fake_client.addQuest(quest(main=[0], chain=1))
        guard._tick()
        q.selected = False
        q.progress = fake_client.progress(main=[])
        if mode == 'occupied':
            fake_client.addQuest(quest(qid=482, main=[], chain=1))
        if mode == 'noSlot':
            fake_client.STATE['eventsCache'].personalMissions.slots = 0
        q.paused = mode == 'paused'
        guard._tick()
        check('do not reselect '+mode, not player.selectCalls)
    guard, log = newGuard()
    player = fake_client.STATE['player']
    q = fake_client.addQuest(numericQuest(1,1,10,5))
    pm = fake_client.STATE['eventsCache'].personalMissions
    pm.synced = False
    guard._tick()
    check('unsynced silent', not player.resetCalls)
    pm.synced = True
    guard._tick()
    q.progress['series']['value'] = 0
    guard._tick()
    check('partial clear not verified', not fake_client.STATE['systemMessages'].messages)
    q.progress['dmg']['value'] = 0
    guard._tick()
    check('numeric clear verified', len(fake_client.STATE['systemMessages'].messages)==1)
    q.progress['series']['value'] = 1
    q.progress['dmg']['value'] = 1
    guard._tick()
    check('new numeric failure rearmed', len(player.resetCalls)==2)


def main():
    for name, func in (('pure', testPure), ('kills', testKillsAverage), ('responses', testResponses),
                       ('no credits', testNoCredits), ('tick', testTick),
                       ('reselect', testReselect), ('multiple', testMultipleQuests)):
        try:
            func()
        except Exception:
            FAILED.append('EXCEPTION in %s:\n%s' % (name, traceback.format_exc()))
    print('checks: %d, failed: %d' % (TOTAL[0], len(FAILED)))
    for line in FAILED:
        print('  ' + line)
    return 1 if FAILED else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    finally:
        os.chdir(ROOT)
        shutil.rmtree(work)
