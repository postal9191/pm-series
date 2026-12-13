# -*- coding: utf-8 -*-
"""PM Series. Контроль первой попытки и середины ограниченных ЛБЗ."""

import os

import BigWorld
import ResMgr

from PlayerEvents import g_playerEvents
from helpers import dependency
from skeletons.gui.server_events import IEventsCache

MOD_ID = 'pm.series'
VERSION = '1.1'
HALF_GOAL_PERCENT = 40

CONFIG_PATH = 'mods/configs/pm.series/config.xml'
LOG_DIR = os.path.join('mods', 'pm.series')
LOG_NAME = 'pm.series.log'
MAX_LOG_SIZE = 4 * 1024 * 1024

REASON_TEXT = {
    'first_battle_failed': u'первый бой серии не выполнен',
    'no_credits': u'в серии пока нет зачётных боёв',
    'low_pace': u'в середине серии накоплено меньше 40% цели',
    'behind_pace': u'первый бой ниже среднего',
}


# --------------------------------------------------------------------------
# утилиты
# --------------------------------------------------------------------------

def _toInt(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _toFloat(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _fmt(pattern, *args):
    try:
        return pattern % args
    except Exception:
        try:
            return u' '.join([unicode(pattern)] + [unicode(a) for a in args])
        except Exception:
            return u''


class _Log(object):
    """Файловый лог. В python.log пишет только при verbose."""

    def __init__(self):
        self.__path = None
        self.__verbose = False

    def init(self, fileName, verbose):
        self.__verbose = bool(verbose)
        try:
            folder = os.path.dirname(fileName)
            if folder and not os.path.isdir(folder):
                os.makedirs(folder)
        except Exception:
            pass
        try:
            self.__path = os.path.abspath(fileName)
        except Exception:
            self.__path = None
        self.note(u'started v%s, log=%s', VERSION, self.__path)

    @property
    def path(self):
        return self.__path

    def note(self, pattern, *args):
        text = _fmt(pattern, *args)
        if self.__path:
            try:
                if (os.path.isfile(self.__path)
                        and os.path.getsize(self.__path) > MAX_LOG_SIZE):
                    os.remove(self.__path)
                handle = open(self.__path, 'ab')
                try:
                    handle.write((text + u'\n').encode('utf-8'))
                    handle.flush()
                finally:
                    handle.close()
            except Exception:
                pass
        if self.__verbose:
            try:
                import debug_utils
                debug_utils.logLongString(MOD_ID, text.encode('utf-8'))
            except Exception:
                pass


# --------------------------------------------------------------------------
# конфиг
# --------------------------------------------------------------------------

class Config(object):
    def __init__(self):
        self.enabled = True
        self.dryRun = False
        self.notify = True
        self.branches = (0, 2, 3)
        self.cooldown = 90
        self.paceRatio = 1.0
        self.tick = 60
        self.verbose = False
        self.logFile = os.path.join(LOG_DIR, LOG_NAME)

    def __repr__(self):
        return 'Config(enabled=%s, dryRun=%s, cooldown=%s, pace=%s, tick=%s)' % (
            self.enabled, self.dryRun, self.cooldown, self.paceRatio, self.tick)


def loadConfig():
    cfg = Config()
    try:
        section = ResMgr.openSection(CONFIG_PATH)
    except Exception:
        section = None
    if section is None:
        return cfg

    def readBool(key, default):
        try:
            return bool(section.readBool(key, default))
        except Exception:
            return default

    def readInt(key, default):
        try:
            return _toInt(section.readInt(key, default), default)
        except Exception:
            return default

    def readFloat(key, default):
        try:
            return _toFloat(section.readFloat(key, default), default)
        except Exception:
            return default

    def readStr(key, default):
        try:
            value = section.readString(key, default)
            return value if value else default
        except Exception:
            return default

    cfg.enabled = readBool('enabled', cfg.enabled)
    cfg.dryRun = readBool('dryRun', cfg.dryRun)
    cfg.notify = readBool('notify', cfg.notify)
    cfg.verbose = readBool('verbose', cfg.verbose)
    cfg.cooldown = max(10, readInt('cooldown', cfg.cooldown))
    cfg.tick = max(10, readInt('tick', cfg.tick))
    cfg.paceRatio = max(0.0, readFloat('paceRatio', cfg.paceRatio))
    branches = []
    for chunk in readStr('branches', '0,2,3').split(','):
        chunk = chunk.strip()
        if chunk.isdigit():
            branches.append(int(chunk))
    if branches:
        cfg.branches = tuple(branches)
    logFile = readStr('logFile', cfg.logFile)
    cfg.logFile = os.path.join(LOG_DIR, logFile) if os.sep not in logFile and '/' not in logFile else logFile
    return cfg


# --------------------------------------------------------------------------
# логика (чистые функции, без клиента - покрываются тестами)
# --------------------------------------------------------------------------

def _count(value):
    return type(value) in (int, long) and value >= 0


def seriesSnapshots(quest):
    """Yield (stage, header, metric or None, done, played, goal, limit).
    Missing data never represents a failed battle or a confirmed zero.
    """
    config = quest.getConditionsConfig() or {}
    progress = quest.getConditionsProgress() or {}
    for header, item in config.iteritems():
        display = getattr(item.get('description'), 'displayType', None)
        if display not in ('biathlon', 'limited'):
            continue
        cfg = item['config']
        side = cfg.get('isMain')
        if side not in (True, False) or not cfg.get('isCumulative'):
            continue
        stage = 'main' if side else 'add'
        h = progress.get(header) or {}
        metric = None
        if display == 'biathlon' and item.get('type') == 'biathlonProgress':
            limit, goal = cfg.get('battlesLimit'), cfg.get('goal')
            flags = h.get('battles')
            if not isinstance(flags, (list, tuple)) or any(
                    type(v) not in (int, long, bool) or v not in (0, 1) for v in flags):
                continue
            done, played = sum(flags), len(flags)
            if not _count(limit) or not _count(goal) or goal > limit:
                continue
        elif display == 'limited' and item.get('type') == 'valueProgress':
            limit, played = cfg.get('goal'), h.get('value')
            candidates = []
            for key, entry in config.iteritems():
                mc = entry.get('config') or {}
                if (key != header and entry.get('type') == 'valueProgress' and
                        mc.get('isMain') == side and mc.get('isCumulative') and mc.get('isAward')):
                    candidates.append(key)
            if len(candidates) != 1:
                continue
            metric = candidates[0]
            goal = config[metric]['config'].get('goal')
            done = (progress.get(metric) or {}).get('value')
        else:
            continue
        if not all(_count(x) for x in (limit, played, goal, done)):
            continue
        if goal > 0 and limit > 1 and played <= limit:
            yield stage, header, metric, done, played, goal, limit


def eligible(quest):
    if (quest is None or quest.isOnPause or not quest.isUnlocked() or quest.isDisabled()
            or quest.isFullCompleted() or quest.needToGetReward()):
        return False
    return quest.getQuestBranch() != 3 or (quest.isFinal() and quest.isAvailable().isValid)


def reasonToReset(quest, paceRatio=1.0):
    if not eligible(quest) or not quest.isInProgress():
        return None
    stage = 'add' if quest.isMainCompleted() else 'main'
    rows = [row for row in seriesSnapshots(quest) if row[0] == stage]
    if len(rows) != 1:
        return None
    _, header, metric, done, played, goal, limit = rows[0]
    if done >= goal or played == 0:
        return None
    # A series of misses can first appear in the garage after several battles.
    if metric is None and done == 0:
        reason = 'first_battle_failed' if played == 1 else 'no_credits'
    elif played == 1:
        if metric is not None and done * limit < goal * paceRatio:
            reason = 'behind_pace'
        else:
            return None
    elif played == limit // 2 and done * 100 < goal * HALF_GOAL_PERCENT:
        reason = 'low_pace'
    else:
        return None
    return stage, metric or header, reason, done, played, goal, limit


def seriesSummary(quest):
    return u'; '.join(u'%s.%s=%s/%s battles=%s/%s' % (stage, metric or header,
                    done, goal, played, limit)
                    for stage, header, metric, done, played, goal, limit in seriesSnapshots(quest))


def bodyGoals(quest, isMain=True):
    """Пороги "за бой" для этапа: killsInBattle:2, damageInBattle:2000 и т.п."""
    chunks = []
    config = quest.getConditionsConfig() or {}
    for name in sorted(config.keys()):
        item = config.get(name) or {}
        conf = item.get('config') or {}
        if _toInt(conf.get('battlesLimit')) > 0:
            continue                                   # это сама серия
        if bool(conf.get('isMain')) != bool(isMain):
            continue
        goal = _toInt(conf.get('goal'))
        if goal > 0:
            chunks.append(u'%s:%s' % (name, goal))
        elif conf.get('dynamicGoal'):
            factor = conf.get('params') or {}
            chunks.append(u'%s:x%s' % (name, factor.get('vehicleHealthFactor', '?')))
    return u','.join(chunks)


# --------------------------------------------------------------------------
# клиентские зависимости (в тестах подменяются)
# --------------------------------------------------------------------------

def getEventsCache():
    try:
        return dependency.instance(IEventsCache)
    except Exception:
        return None


def getPlayer():
    try:
        return BigWorld.player()
    except Exception:
        return None


def processSystemMessages(text):
    try:
        from gui import SystemMessages
        SystemMessages.pushMessage(text, type=SystemMessages.SM_TYPE.Warning)
    except Exception:
        pass


# --------------------------------------------------------------------------
# основной цикл
# --------------------------------------------------------------------------

class SeriesGuard(object):

    def __init__(self, cfg, log):
        self.__cfg = cfg
        self.__log = log
        self.__timer = None
        self.__started = False
        self.__dumped = False
        self.__account = None
        self.__pending = None  # token, timestamp, reset context (None for select)
        self.__waiting = {}    # accepted or uncertain reset, awaiting cache
        self.__lastAction = {}
        self.__fails = {}
        self.__blocked = {}

    # ---- жизнь ----------------------------------------------------------
    def start(self):
        if self.__started:
            return
        self.__started = True
        self.__log.note(u'subscribe events')
        g_playerEvents.onAccountBecomePlayer += self._onAccountBecomePlayer
        g_playerEvents.onAccountBecomeNonPlayer += self._onAccountBecomeNonPlayer
        self.__bindEvents()
        self._schedule(30.0)

    def __bindEvents(self):
        """Подписка на кэш событий: на импорте мода он может быть ещё не готов."""
        eventsCache = getEventsCache()
        if eventsCache is None:
            return
        try:
            if not getattr(eventsCache, '_pmSeriesBound', False):
                eventsCache.onProgressUpdated += self._onProgressUpdated
                eventsCache.onSyncCompleted += self._onProgressUpdated
                setattr(eventsCache, '_pmSeriesBound', True)
        except Exception:
            pass

    def stop(self):
        if not self.__started:
            return
        self.__started = False
        try:
            g_playerEvents.onAccountBecomePlayer -= self._onAccountBecomePlayer
            g_playerEvents.onAccountBecomeNonPlayer -= self._onAccountBecomeNonPlayer
        except Exception:
            pass
        eventsCache = getEventsCache()
        try:
            if eventsCache is not None:
                eventsCache.onProgressUpdated -= self._onProgressUpdated
                eventsCache.onSyncCompleted -= self._onProgressUpdated
                setattr(eventsCache, '_pmSeriesBound', False)
        except Exception:
            pass
        self.__cancelTimer()

    # ---- события --------------------------------------------------------
    def _onAccountBecomePlayer(self, *args):
        self.__log.note(u'account become player')
        self.__dumped = False
        self.__bindEvents()
        self._schedule(2.0)

    def _onAccountBecomeNonPlayer(self, *args):
        self.__log.note(u'account become non player')
        self.__cancelTimer()

    def _onProgressUpdated(self, *args):
        self._schedule(1.0)

    # ---- таймер ---------------------------------------------------------
    def _schedule(self, delay):
        if not self.__started:
            return
        self.__cancelTimer()
        try:
            self.__timer = BigWorld.callback(delay, self._onTimer)
        except Exception:
            self.__timer = None

    def __cancelTimer(self):
        if self.__timer is not None:
            try:
                BigWorld.cancelCallback(self.__timer)
            except Exception:
                pass
            self.__timer = None

    def _onTimer(self):
        self.__timer = None
        try:
            self._tick()
        except Exception:
            self.__log.note(u'tick failed, rescheduling')
            try:
                import traceback
                self.__log.note(u'%s', traceback.format_exc().decode('utf-8', 'replace'))
            except Exception:
                pass
        if self.__timer is None:
            self._schedule(2.0 if self.__pending or self.__waiting else self.__cfg.tick)

    # ---- собственно работа ----------------------------------------------
    def _tick(self):
        if not self.__cfg.enabled:
            return
        player = getPlayer()
        if player is None or not hasattr(player, 'resetPersonalMissions'):
            return                                     # мы в бою или не в аккаунте
        eventsCache = getEventsCache()
        if eventsCache is None:
            return
        try:
            personalMissions = eventsCache.getPersonalMissions()
        except Exception:
            return
        if personalMissions is None:
            return
        try:
            if not personalMissions.isQuestsProgressSynced():
                return
            quests = personalMissions.getAllQuests()
        except Exception:
            return
        if not quests:
            return

        account = getattr(player, 'databaseID', None) or id(player)
        if self.__account != account:
            self.__account = account
            self.__pending = None
            self.__waiting.clear()
            self.__lastAction.clear()
            self.__fails.clear()
            self.__blocked.clear()
            self.__dumped = False
        if not self.__dumped:
            self.__dumped = True
            self._dump(quests)

        now = self._now()
        if self.__pending:
            token, sent, context = self.__pending
            if now - sent < 180:
                return
            self.__pending = None
            self.__log.note(u'request timeout')
            if context:
                self.__waiting[context[0]] = (context, False, sent)
        for qid in sorted(self.__waiting.keys()):
            try:
                if self._verify(qid, quests.get(qid), personalMissions, player, now):
                    return
            except Exception:
                self.__log.note(u'verification failed quest=%s', qid)
        for qid in sorted(quests.keys()):
            quest = quests.get(qid)
            try:
                if not quest or qid in self.__waiting or quest.getQuestBranch() not in self.__cfg.branches:
                    continue
                decision = reasonToReset(quest, self.__cfg.paceRatio)
                if decision and self.__handle(quest, decision, now, player):
                    return
            except Exception:
                self.__log.note(u'quest %s evaluation failed', qid)

    def __handle(self, quest, decision, now, player):
        qid, branch = quest.getID(), quest.getQuestBranch()
        if now < self.__blocked.get(qid, 0):
            return False
        previous = self.__lastAction.get(qid)
        if previous and previous[0] == decision and now - previous[1] < self.__cfg.cooldown:
            return False
        self.__lastAction[qid] = (decision, now)
        stage, key, reason, done, played, goal, limit = decision
        name = self._questName(quest)
        self.__log.note(u'%s quest=%s branch=%s stage=%s cond=%s %s/%s battles=%s/%s reason=%s body=%s [%s]',
                        u'DRY' if self.__cfg.dryRun else u'RESET', qid, branch, stage, key,
                        done, goal, played, limit, reason, bodyGoals(quest, stage == 'main') or u'-', name)
        if self.__cfg.dryRun:
            return False
        context = (qid, branch, stage, key, reason, name)
        token = object()
        self.__pending = token, now, context

        def response(resultID, errorText):
            if not self.__pending or self.__pending[0] is not token:
                return
            self.__pending = None
            if type(resultID) in (int, long) and resultID >= 0:
                self.__log.note(u'reset accepted quest=%s code=%s', qid, resultID)
                self.__waiting[qid] = (context, True, self._now())
                self.__fails.pop(qid, None)
                self.__blocked.pop(qid, None)
            else:
                count = self.__fails.get(qid, 0) + 1
                self.__fails[qid] = count
                self.__log.note(u'reset rejected quest=%s code=%s error=%r fails=%s', qid, resultID, errorText, count)
                if count >= 3:
                    self.__blocked[qid] = self._now() + 1800
                    self.__fails.pop(qid, None)
            self._schedule(0.5)
        try:
            player.resetPersonalMissions([int(qid)], branch, response)
        except Exception:
            if self.__pending and self.__pending[0] is token:
                self.__pending = None
            self.__log.note(u'reset call failed quest=%s', qid)
        return True

    def _verify(self, qid, quest, missions, player, now):
        context, accepted, sent = self.__waiting[qid]
        _, branch, stage, key, reason, name = context
        if quest is None or quest.getQuestBranch() != branch:
            return False
        rows = [r for r in seriesSnapshots(quest) if r[0] == stage and (r[2] or r[1]) == key]
        if len(rows) != 1 or rows[0][3:5] != (0, 0):
            if accepted and now - sent > 180:
                self.__log.note(u'reset unverified quest=%s', qid)
                self.__waiting[qid] = (context, False, sent)
            return False
        del self.__waiting[qid]
        self.__lastAction.pop(qid, None)
        self.__log.note(u'reset verified quest=%s stage=%s mainCompleted=%s selected=%s',
                        qid, stage, quest.isMainCompleted(), quest.isInProgress())
        if not accepted or self.__cfg.dryRun or now - sent > 180:
            return False
        if self.__cfg.notify:
            processSystemMessages(u'%s: прогресс «%s» сброшен — %s' % (MOD_ID, name, REASON_TEXT[reason]))
        if (quest.isInProgress() or not eligible(quest) or not quest.canBeSelected()
                or quest.isMainCompleted() != (stage == 'add') or not quest.isAvailable().isValid):
            return False
        selected = missions.getSelectedQuestsForBranch(branch)
        slots = missions.getQuestsProgress(branch)
        if (slots is None or slots.getPersonalMissionsFreeSlots() <= 0 or qid in selected
                or any(q.getChainID() == quest.getChainID() for q in selected.values())):
            return False
        ids = [int(qid)] + sorted(int(k) for k in selected)
        token = object()
        self.__pending = token, now, None

        def selectedResponse(code, errorText):
            if self.__pending and self.__pending[0] is token:
                self.__pending = None
                self.__log.note(u'reselect result quest=%s code=%s error=%r', qid, code, errorText)
                self._schedule(0.5)
        try:
            self.__log.note(u'reselect quest=%s branch=%s', qid, branch)
            player.selectPersonalMissions(ids, branch, selectedResponse)
        except Exception:
            self.__pending = None
            self.__log.note(u'reselect call failed quest=%s', qid)
        return True

    # ---- лог ------------------------------------------------------------
    def _dump(self, quests):
        try:
            self.__log.note(u'dump start, quests=%s', len(quests))
            for questID in sorted(quests.keys()):
                quest = quests.get(questID)
                if quest is None:
                    continue
                summary = seriesSummary(quest)
                if not summary:
                    continue
                self.__log.note(
                    u'dump quest=%s branch=%s selected=%s final=%s full=%s %s | %s',
                    questID, quest.getQuestBranch(), quest.isInProgress(),
                    quest.isFinal(), quest.isFullCompleted(),
                    self._questName(quest), summary)
            self.__log.note(u'dump end')
        except Exception:
            self.__log.note(u'dump failed')

    def _questName(self, quest):
        try:
            return quest.getUserName()
        except Exception:
            try:
                return quest.getShortUserName()
            except Exception:
                return u'?'

    def _now(self):
        try:
            return BigWorld.time()
        except Exception:
            import time
            return time.time()


# --------------------------------------------------------------------------
# точка входа
# --------------------------------------------------------------------------

_g_guard = None


def init():
    global _g_guard
    if _g_guard is not None:
        return _g_guard
    cfg = loadConfig()
    log = _Log()
    log.init(cfg.logFile, cfg.verbose)
    _g_guard = SeriesGuard(cfg, log)
    _g_guard.start()
    return _g_guard


init()
