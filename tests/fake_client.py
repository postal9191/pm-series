# -*- coding: utf-8 -*-
"""Фейковый клиент для оффлайн-тестов pm.series (python 2.7)."""

import os
import sys
import types

MODULES = {}


class FakeEvent(object):

    def __init__(self):
        self.handlers = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self

    def __isub__(self, handler):
        if handler in self.handlers:
            self.handlers.remove(handler)
        return self

    def clear(self):
        del self.handlers[:]

    def fire(self, *args):
        for handler in list(self.handlers):
            handler(*args)


class FakeSection(object):

    def __init__(self, values=None):
        self.values = values or {}

    def _get(self, key, default):
        return self.values.get(key, default)

    def readBool(self, key, default=False):
        value = self._get(key, default)
        return bool(value)

    def readInt(self, key, default=0):
        return int(self._get(key, default))

    def readFloat(self, key, default=0.0):
        return float(self._get(key, default))

    def readString(self, key, default=''):
        return self._get(key, default)


class Header(object):
    def __init__(self, display):
        self.displayType = display


class FakeQuest(object):

    def __init__(self, questID, branch, config, progress,
                 selected=True, paused=False, fullCompleted=False, unlocked=True,
                 final=True, name=None, mainCompleted=False, disabled=False,
                 reward=False, available=True, chain=None):
        self.questID = questID
        self.branch = branch
        self.config = config
        self.progress = progress
        self.selected = selected
        self.paused = paused
        self.fullCompleted = fullCompleted
        self.unlocked = unlocked
        self.final = final
        self.mainCompleted = mainCompleted
        self.disabled = disabled
        self.reward = reward
        self.available = available
        self.chain = chain if chain is not None else questID
        self.name = name or ('quest_%s' % questID)

    # ---- API PersonalMission ----
    def getID(self):
        return self.questID

    def getQuestBranch(self):
        return self.branch

    def getUserName(self):
        return self.name

    def getShortUserName(self):
        return self.name

    def isInProgress(self):
        return self.selected

    @property
    def isOnPause(self):
        return self.paused

    def isFullCompleted(self, isRewardReceived=None):
        return self.fullCompleted

    def isUnlocked(self):
        return self.unlocked

    def isFinal(self):
        return self.final

    def isMainCompleted(self):
        return self.mainCompleted

    def isDisabled(self):
        return self.disabled

    def needToGetReward(self):
        return self.reward

    def isAvailable(self):
        result = _Obj()
        result.isValid = self.available
        return result

    def canBeSelected(self):
        return self.unlocked and not self.selected and not self.fullCompleted

    def getChainID(self):
        return self.chain

    def getConditionsConfig(self):
        return self.config

    def getConditionsProgress(self):
        return self.progress


class FakePlayer(object):

    def __init__(self):
        self.resetCalls = []
        self.selectCalls = []
        self.databaseID = 42
        self.resetResult = 0
        self.resetError = ''
        self.defer = False
        self.callbacks = []
        self.onReset = None

    def resetPersonalMissions(self, ids, branch, callback):
        self.resetCalls.append((list(ids), branch))
        if self.onReset is not None:
            self.onReset()
        if self.defer:
            self.callbacks.append(callback)
        elif callback is not None:
            callback(self.resetResult, self.resetError)

    def selectPersonalMissions(self, ids, branch, callback):
        self.selectCalls.append((list(ids), branch))
        if callback is not None:
            callback(0, '')


class FakePersonalMissions(object):

    def __init__(self, quests, synced=True):
        self.quests = quests
        self.synced = synced

    def isQuestsProgressSynced(self):
        return self.synced

    def getSelectedQuestsForBranch(self, branch):
        return {k: q for k, q in self.quests.items() if q.isInProgress() and q.branch == branch}

    def getQuestsProgress(self, branch):
        return self

    def getPersonalMissionsFreeSlots(self):
        return getattr(self, 'slots', 1)

    def getAllQuests(self):
        return self.quests


class FakeEventsCache(object):

    def __init__(self, quests, synced=True):
        self.onProgressUpdated = FakeEvent()
        self.onSyncCompleted = FakeEvent()
        self.personalMissions = FakePersonalMissions(quests, synced)

    def getPersonalMissions(self):
        return self.personalMissions


class _Obj(object):
    pass


class FakeSystemMessages(object):
    SM_TYPE = _Obj()

    def __init__(self):
        self.messages = []
        FakeSystemMessages.SM_TYPE.Warning = 1

    def pushMessage(self, text, type=None):
        self.messages.append(text)


class FakeBigWorld(object):

    def __init__(self):
        self.clock = 1000.0
        self.player = None
        self.callbacks = {}
        self.nextID = 1

    def time(self):
        return self.clock

    def player_(self):
        return self.player

    def callback(self, delay, function, *args):
        ident = self.nextID
        self.nextID += 1
        self.callbacks[ident] = (delay, function, args)
        return ident

    def cancelCallback(self, ident):
        self.callbacks.pop(ident, None)

    def runCallbacks(self, limit=100):
        ran = 0
        while self.callbacks and ran < limit:
            ident = sorted(self.callbacks.keys())[0]
            delay, function, args = self.callbacks.pop(ident)
            ran += 1
            function(*args)
        return ran


STATE = {
    'player': None,
    'eventsCache': None,
    'systemMessages': None,
    'quests': {},
    'sections': {},
    'clock': [1000.0],
    'callbacks': {},
    'nextID': [1],
}

_MODULES = {}


def _callback(delay, function, *args):
    ident = STATE['nextID'][0]
    STATE['nextID'][0] += 1
    STATE['callbacks'][ident] = (delay, function, args)
    return ident


def _cancelCallback(ident):
    STATE['callbacks'].pop(ident, None)


def runCallbacks(limit=100):
    ran = 0
    while STATE['callbacks'] and ran < limit:
        ident = sorted(STATE['callbacks'].keys())[0]
        delay, function, args = STATE['callbacks'].pop(ident)
        ran += 1
        function(*args)
    return ran


def _ensureModules():
    """Создаёт фейковые модули ОДИН раз: мод держит ссылки на них с импорта."""
    if _MODULES:
        return _MODULES

    bigWorld = types.ModuleType('BigWorld')
    bigWorld.player = lambda: STATE['player']
    bigWorld.time = lambda: STATE['clock'][0]
    bigWorld.callback = _callback
    bigWorld.cancelCallback = _cancelCallback
    _MODULES['BigWorld'] = bigWorld
    sys.modules['BigWorld'] = bigWorld

    resMgr = types.ModuleType('ResMgr')
    resMgr.openSection = lambda path: STATE['sections'].get(path)
    resMgr.isFile = lambda path: path in STATE['sections']
    _MODULES['ResMgr'] = resMgr
    sys.modules['ResMgr'] = resMgr

    playerEvents = types.ModuleType('PlayerEvents')
    playerEvents.g_playerEvents = _Obj()
    playerEvents.g_playerEvents.onAccountBecomePlayer = FakeEvent()
    playerEvents.g_playerEvents.onAccountBecomeNonPlayer = FakeEvent()
    _MODULES['PlayerEvents'] = playerEvents
    sys.modules['PlayerEvents'] = playerEvents

    helpers = types.ModuleType('helpers')
    dependency = types.ModuleType('helpers.dependency')
    dependency.instance = lambda klass: STATE['eventsCache']
    helpers.dependency = dependency
    _MODULES['helpers'] = helpers
    _MODULES['helpers.dependency'] = dependency
    sys.modules['helpers'] = helpers
    sys.modules['helpers.dependency'] = dependency

    class IEventsCache(object):
        pass

    skeletons = types.ModuleType('skeletons')
    skeletonsGui = types.ModuleType('skeletons.gui')
    skeletonsServerEvents = types.ModuleType('skeletons.gui.server_events')
    skeletonsServerEvents.IEventsCache = IEventsCache
    skeletons.gui = skeletonsGui
    _MODULES['skeletons'] = skeletons
    _MODULES['skeletons.gui'] = skeletonsGui
    _MODULES['skeletons.gui.server_events'] = skeletonsServerEvents
    sys.modules['skeletons'] = skeletons
    sys.modules['skeletons.gui'] = skeletonsGui
    sys.modules['skeletons.gui.server_events'] = skeletonsServerEvents

    gui = types.ModuleType('gui')
    _MODULES['gui'] = gui
    sys.modules['gui'] = gui

    return _MODULES


def install(configValues=None, quests=None, synced=True):
    """Сбрасывает состояние фейков, не пересоздавая модули."""
    modules = _ensureModules()

    STATE['clock'] = [1000.0]
    STATE['callbacks'] = {}
    STATE['nextID'] = [1]
    STATE['player'] = FakePlayer()
    STATE['quests'] = quests if quests is not None else {}
    STATE['eventsCache'] = FakeEventsCache(STATE['quests'], synced)
    STATE['systemMessages'] = FakeSystemMessages()
    STATE['sections'] = {
        'mods/configs/pm.series/config.xml': FakeSection(configValues or {}),
    }

    modules['gui'].SystemMessages = STATE['systemMessages']
    events = modules['PlayerEvents'].g_playerEvents
    events.onAccountBecomePlayer.clear()
    events.onAccountBecomeNonPlayer.clear()
    return STATE


def addQuest(quest):
    STATE['quests'][quest.getID()] = quest
    STATE['eventsCache'].personalMissions.quests = STATE['quests']
    return quest


def setQuests(quests):
    STATE['quests'] = quests
    STATE['eventsCache'].personalMissions.quests = quests
    return quests


def advance(seconds):
    STATE['clock'][0] += seconds
    return STATE['clock'][0]


def config(main=None, add=None, mainGoal=4, mainLimit=7, addGoal=5, addLimit=7):
    """Конфиг условий в формате клиента (как pm2_7_3_10)."""
    result = {
        'damageInBattle': {
            'type': 'VALUE',
            'config': {'isMain': True, 'dynamicGoal': True,
                       'params': {'vehicleHealthFactor': 2}},
            'description': 'regular',
        },
    }
    if main is not None:
        result['battlesSeries'] = {
            'type': 'biathlonProgress',
            'config': {'goal': mainGoal, 'battlesLimit': mainLimit,
                       'isMain': True, 'isAward': True, 'isCumulative': True},
            'description': Header('biathlon'),
        }
    if add is not None:
        result['battlesSeriesAdv'] = {
            'type': 'biathlonProgress',
            'config': {'goal': addGoal, 'battlesLimit': addLimit,
                       'isMain': False, 'isAward': True, 'isCumulative': True},
            'description': Header('biathlon'),
        }
    return result


def progress(main=None, add=None, mainValue=None, addValue=None,
             mainGoal=4, addGoal=5):
    result = {}
    if main is not None:
        entry = {'goal': mainGoal, 'battles': list(main)}
        if mainValue is not None:
            entry['value'] = mainValue
        result['battlesSeries'] = entry
    if add is not None:
        entry = {'goal': addGoal, 'battles': list(add)}
        if addValue is not None:
            entry['value'] = addValue
        result['battlesSeriesAdv'] = entry
    return result

