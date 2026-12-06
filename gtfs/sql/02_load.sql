-- В route_details у маршрута храним код вида, а его расшифровку (например, 11 -> trolley) записываем один раз в transport_codes, что поможет свести базу данных к нфбк.
CREATE TABLE lab.transport_codes (route_type smallint PRIMARY KEY, transport_type text NOT NULL UNIQUE);
INSERT INTO lab.transport_codes (route_type, transport_type)
SELECT DISTINCT route_type, transport_type FROM lab.route_details;

ALTER TABLE lab.route_details
    ALTER COLUMN route_type SET NOT NULL,
    ADD FOREIGN KEY (route_type) REFERENCES lab.transport_codes,
    DROP COLUMN transport_type;

-- После нормализации данные о маршрутах и видах транспорта хранятся в отдельных таблицах.
-- Представление routes восстанавливает исходную структуру таблицы,
-- обеспечивая совместимость с ранее написанными запросами без повторного хранения данных.
CREATE VIEW lab.routes AS
SELECT route_id, agency_id, route_short_name, route_long_name, route_type, transport_type
FROM lab.route_details JOIN lab.transport_codes USING (route_type);

-- В shapes идентификатор shape_id не уникален, поскольку одна траектория содержит несколько точек.
-- Выделяем уникальные идентификаторы траекторий в shape_paths,
-- чтобы установить внешние ключи из trips и shapes и обеспечить ссылочную целостность.
CREATE TABLE lab.shape_paths (shape_id text PRIMARY KEY);

INSERT INTO lab.shape_paths (shape_id)
SELECT shape_id FROM lab.shapes UNION SELECT shape_id FROM lab.trips WHERE shape_id IS NOT NULL;

ALTER TABLE lab.shapes ADD FOREIGN KEY (shape_id) REFERENCES lab.shape_paths (shape_id);
ALTER TABLE lab.trips ADD FOREIGN KEY (shape_id) REFERENCES lab.shape_paths (shape_id);
