"""The approved, deterministic, in-memory synthetic sample (DL-01)."""
import csv
import io
import random


def generate_sample() -> bytes:
    rng = random.Random(20261211)
    rows = []
    for index in range(1, 13):
        rows.append([f'S{index:03d}', rng.choice(('north', 'south', 'east', 'west')),
                     f'{rng.randrange(100, 10001) / 100:.2f}',
                     rng.choice(('New release', 'Restock', 'Gift'))])
    rows[2][2] = rows[8][2] = rows[4][3] = ''
    rows[7] = rows[1].copy()
    output = io.StringIO(newline='')
    writer = csv.writer(output, quoting=csv.QUOTE_ALL, lineterminator='\r\n')
    writer.writerow(('record_id', 'category', 'amount', 'note'))
    writer.writerows(rows)
    return output.getvalue().encode('utf-8')
