INSERT INTO route_details (route_id, route_type, transport_type)
VALUES ('bus', 3, 'bus'), ('trolley', 3, 'trolley');
INSERT INTO calendar (service_id, week_mask, start_date, end_date) VALUES
    ('weekday', B'1111100', '2026-01-01', '2019-12-30'),
    ('summer', B'1111111', '2026-06-01', '2026-08-31');
INSERT INTO stops (stop_id, stop_name) VALUES ('1', '  Пять  углов '), ('2', 'ПЯТЬ УГЛОВ');
INSERT INTO shapes (shape_id, shape_pt_sequence, shape_pt_lat, shape_pt_lon)
VALUES ('known', 1, 60, 30);
INSERT INTO trips (route_id, service_id, trip_id, direction_id, shape_id) VALUES
    ('bus', 'weekday', '1', 0, 'known'), ('bus', 'weekday', '2', 0, 'known'),
    ('bus', 'weekday', '3', 0, 'missing'), ('bus', 'weekday', '4', 0, NULL);
INSERT INTO stop_times (trip_id, stop_id, stop_sequence, arrival_time, departure_time)
SELECT trip_id, '1', 1, interval '8 hours', interval '8 hours' FROM trips WHERE trip_id <> '4';
INSERT INTO frequencies (trip_id, start_time, end_time, headway_secs)
SELECT trip_id, interval '8 hours', interval '9 hours', 600 FROM trips WHERE trip_id <> '3';
