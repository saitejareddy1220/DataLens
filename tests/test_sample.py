from datalens.sample import generate_sample
from datalens.csv_io import parse_csv


def test_sample_exact_rows_and_repeated_bytes():
    raw = generate_sample()
    assert raw == generate_sample()
    parsed = parse_csv(raw)
    assert parsed.headers == ('record_id', 'category', 'amount', 'note')
    rows = parsed.frame.fillna('').values.tolist()
    assert len(rows) == 12
    assert rows[7] == rows[1]
    assert rows[2][2] == rows[8][2] == rows[4][3] == ''
    assert [r[0] for r in rows] == ['S001','S002','S003','S004','S005','S006','S007','S002','S009','S010','S011','S012']
    # Freeze all generated values, independently reviewed with the generator.
    assert raw.startswith(b'"record_id","category","amount","note"\r\n')
    assert rows == [
        ['S001','west','25.10','New release'], ['S002','east','48.77','Gift'],
        ['S003','west','','New release'], ['S004','south','71.70','Gift'],
        ['S005','south','80.17',''], ['S006','east','24.35','Restock'],
        ['S007','east','24.42','Gift'], ['S002','east','48.77','Gift'],
        ['S009','east','','New release'], ['S010','east','43.63','Restock'],
        ['S011','south','24.23','New release'], ['S012','south','49.27','Restock']]
