STAGE_LABELS = {"new": "Новая", "qualification": "Квалификация", "proposal": "Коммерческое предложение",
                "contract": "Согласование договора", "won": "Выиграна", "lost": "Проиграна"}
ROLE_LABELS = {"manager": "Менеджер", "head": "Руководитель", "admin": "Администратор"}
KIND_LABELS = {"call": "Звонок", "meeting": "Встреча", "email": "Письмо", "note": "Заметка"}
CATEGORY_LABELS = {"active": "Активен", "in_progress": "В работе", "prospect": "Потенциальный", "inactive": "Неактивен"}
AUDIT_LABELS = {"login": "Вход в систему", "user_created": "Создана учётная запись", "user_registered": "Саморегистрация менеджера",
                "client_saved": "Клиент сохранён", "deal_created": "Сделка создана", "deal_updated": "Сделка изменена",
                "deal_deleted": "Сделка удалена", "stage_undone": "Смена этапа отменена", "backup_created": "Резервная копия",
                "integrity_checked": "Проверка целостности", "password_reset": "Сброс пароля"}
AUDIT_PREFIXES = {"stage:": "Смена этапа: ", "deal_assigned:": "Сделка передана: ", "contact:": "Контакт: ",
                  "role_changed:": "Изменена роль: ", "client_deleted:": "Клиент удалён "}


def audit_caption(action):
    if action in AUDIT_LABELS:
        return AUDIT_LABELS[action]
    for prefix, text in AUDIT_PREFIXES.items():
        if action.startswith(prefix):
            tail = action[len(prefix):]
            if prefix == "client_deleted:":
                deals, _, contacts = tail.partition(":")
                return f"{text}(сделок: {deals}, контактов: {contacts})"
            tail = {**STAGE_LABELS, **ROLE_LABELS, **KIND_LABELS}.get(tail, tail)
            return text + tail
    return action
