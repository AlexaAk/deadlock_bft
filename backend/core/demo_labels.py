DEMO_SOURCE = "Демо-данные"
LEGACY_DEMO_SOURCES = (
    "Синтетический каталог БФТ; учебные ставки",
    "Синтетический контрольный набор БФТ",
)


def demo_source_label(source):
    return DEMO_SOURCE if source in LEGACY_DEMO_SOURCES else source
