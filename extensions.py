from abc import ABC, abstractmethod
from dataclasses import dataclass, asdict
import json, time
from uuid import uuid4
from model import STAGES


@dataclass(frozen=True)
class DealState:
    state_id: str
    snapshot: str
    created_at: int


class IUndoableCommand(ABC):
    @abstractmethod
    def execute(self): ...
    @abstractmethod
    def undo(self): ...
    @abstractmethod
    def redo(self): ...


class ChangeStageCommand(IUndoableCommand):
    def __init__(self, controller, deal, stage):
        self.ctrl, self.before, self.after = controller, deal, None
        self.old_stage, self.new_stage = deal.stage, stage
        self.saved_state = DealState(uuid4().hex, json.dumps(asdict(deal)), int(time.time()))

    def execute(self):
        if self.ctrl.access(self.before.id) != self.before:
            raise ValueError("Сделка изменилась. Откройте карточку заново.")
        self.after = self.ctrl.move(self.before.id, self.new_stage)

    def undo(self):
        if self.ctrl.access(self.before.id) != self.after:
            raise ValueError("Отмена невозможна: карточка изменилась.")
        self.ctrl.save_deal(self.before, "stage_undone")

    def redo(self):
        self.execute()


class UndoStack:
    def __init__(self): self.items = []
    def push(self, command): self.items.append(command)
    def pop(self): return self.items.pop()


class CommandDispatcher:
    def __init__(self):
        self.executed, self.undone = UndoStack(), UndoStack()

    def run(self, command):
        command.execute()
        self.executed.push(command)
        self.undone.items.clear()

    def _transfer(self, src, dst, method):
        if src.items:
            try:
                getattr(src.items[-1], method)()
            except (ValueError, PermissionError):
                src.pop()  # the card was changed or deleted: drop the stale command
                raise
            dst.push(src.pop())

    def undo_last(self): self._transfer(self.executed, self.undone, "undo")
    def redo_last(self): self._transfer(self.undone, self.executed, "redo")


class OperationController:
    def __init__(self, dispatcher): self.dispatcher = dispatcher
    def request_undo(self): self.dispatcher.undo_last()
    def request_redo(self): self.dispatcher.redo_last()


class CommandFactory:
    def __init__(self, ctrl): self.ctrl = ctrl
    def create_stage_command(self, deal, stage): return ChangeStageCommand(self.ctrl, deal, stage)
    def create_dispatcher(self): return CommandDispatcher()


@dataclass(frozen=True)
class ScoringResult:
    success_probability: float
    recommendation: str
    factors: list


class IScoringAlgorithm(ABC):
    @abstractmethod
    def estimate(self, deal, client): ...
    def name(self): return type(self).__name__


class BaselineAlgorithm(IScoringAlgorithm):
    def estimate(self, deal, client):
        return ScoringResult((.1, .3, .5, .75, 1., 0.)[STAGES.index(deal.stage)],
                             "Демонстрационная оценка по этапу", [deal.stage])


class MachineLearningAlgorithm(IScoringAlgorithm):
    def estimate(self, deal, client):
        raise NotImplementedError("Для этой стратегии требуется обученная модель.")


class AlgorithmSelector:
    def select(self, preference):
        return {"baseline": BaselineAlgorithm, "ml": MachineLearningAlgorithm}[preference]()


class ScoringController:
    def __init__(self, clients):
        self.clients, self.selector = clients, AlgorithmSelector()
        self.switch_algorithm("baseline")
    def run(self, deal):
        return self.current.estimate(deal, self.clients.get(deal.client_id))
    def switch_algorithm(self, name):
        self.current = self.selector.select(name)


@dataclass(frozen=True)
class OmnichannelEvent:
    event_id: str
    channel: str
    raw_data: str
    received_at: int


class IObserver(ABC):
    @abstractmethod
    def update(self, event): ...


class IPublisher(ABC):
    @abstractmethod
    def subscribe(self, observer): ...
    @abstractmethod
    def unsubscribe(self, observer): ...
    @abstractmethod
    def notify(self, event): ...


class ExternalEventPublisher(IPublisher):
    def __init__(self, channel): self.channel, self.subscribers = channel, []
    def subscribe(self, observer): self.subscribers.append(observer)
    def unsubscribe(self, observer): self.subscribers.remove(observer)
    def notify(self, event):
        for o in tuple(self.subscribers): o.update(event)
    def receive_webhook(self, data):
        self.notify(OmnichannelEvent(uuid4().hex, self.channel, data, int(time.time())))


class RealtimeHandler(IObserver):
    def __init__(self, controller): self.controller = controller
    def update(self, event): self.route_message(event)
    def route_message(self, event): self.controller.record(**json.loads(event.raw_data))


class UiNotificationListener(IObserver):
    def __init__(self, ui): self.ui = ui
    def update(self, event): self.ui.show_popup(event)


class IntegrationFactory:
    def create_publisher(self, channel): return ExternalEventPublisher(channel)
    def create_handler(self, controller): return RealtimeHandler(controller)


class OmnichannelController:
    def __init__(self, controller):
        self.factory, self.channels = IntegrationFactory(), {}
        self.handler = self.factory.create_handler(controller)
    def register_integration(self, channel):
        if channel not in self.channels:
            self.channels[channel] = self.factory.create_publisher(channel)
            self.channels[channel].subscribe(self.handler)
        return self.channels[channel]
