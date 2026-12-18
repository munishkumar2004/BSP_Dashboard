import os
import tempfile
from unittest.mock import patch

import pandas as pd
from django.test import TestCase

from analytics.analyzer import DataAnalyzer
from analytics.cleaner import DataCleaner


def create_test_csv():
    """Create a temporary CSV for tests."""
    data = {
        'name': ['Munish', 'Raj', 'Priya', 'Munish', 'Ankit'],
        'age': [25, 30, None, 25, 35],
        'salary': [30000, 45000, 50000, 30000, None],
        'city': ['Bhilai', 'Raipur', 'Durg', 'Bhilai', 'Bhilai'],
    }
    df = pd.DataFrame(data)

    temp_file = tempfile.NamedTemporaryFile(
        mode='w', suffix='.csv', delete=False, newline=''
    )
    df.to_csv(temp_file.name, index=False)
    temp_file.close()
    return temp_file.name


class DataAnalyzerTestCase(TestCase):
    """Test DataAnalyzer class."""

    def setUp(self):
        self.csv_path = create_test_csv()
        self.analyzer = DataAnalyzer(self.csv_path)

    def tearDown(self):
        if os.path.exists(self.csv_path):
            os.remove(self.csv_path)

    def test_analyzer_loads_data(self):
        self.assertEqual(len(self.analyzer.df), 5)
        self.assertEqual(len(self.analyzer.df.columns), 4)

    def test_get_head(self):
        head = self.analyzer.get_head()
        self.assertIn('<table', head)
        self.assertIn('Munish', head)

    def test_get_columns(self):
        cols = self.analyzer.get_columns()
        self.assertIn('name', cols)
        self.assertIn('age', cols)
        self.assertIn('salary', cols)

    def test_get_data_quality(self):
        quality = self.analyzer.get_data_quality()
        self.assertEqual(quality['total_rows'], 5)
        self.assertEqual(quality['total_columns'], 4)
        self.assertGreater(quality['missing_values'], 0)
        self.assertGreater(quality['duplicate_rows'], 0)

    def test_get_chart(self):
        chart = self.analyzer.get_chart()
        self.assertIsNotNone(chart)

    def test_get_text_analysis(self):
        text_analysis = self.analyzer.get_text_analysis()
        self.assertIsNotNone(text_analysis)
        self.assertIn('column_name', text_analysis)


class DataAnalyzerExtraTestCase(TestCase):
    """Extra analyzer coverage: correlation heatmap, time series."""

    def tearDown(self):
        if getattr(self, 'csv_path', None) and os.path.exists(self.csv_path):
            os.remove(self.csv_path)

    def _make_csv(self, data):
        df = pd.DataFrame(data)
        f = tempfile.NamedTemporaryFile(
            mode='w', suffix='.csv', delete=False, newline=''
        )
        df.to_csv(f.name, index=False)
        f.close()
        self.csv_path = f.name
        return f.name

    def test_correlation_heatmap(self):
        path = self._make_csv({
            'x': [1, 2, 3, 4, 5],
            'y': [2, 4, 6, 8, 10],
            'z': [5, 3, 4, 2, 1],
        })
        analyzer = DataAnalyzer(path)
        chart = analyzer.get_correlation_heatmap()
        self.assertIsNotNone(chart)

    def test_time_series_chart(self):
        path = self._make_csv({
            'date': ['2024-01-01', '2024-01-02', '2024-01-03'],
            'value': [10, 20, 15],
        })
        analyzer = DataAnalyzer(path)
        chart = analyzer.get_time_series_chart()
        self.assertIsNotNone(chart)


class DataCleanerTestCase(TestCase):
    """Test DataCleaner class."""

    def setUp(self):
        self.csv_path = create_test_csv()

    def tearDown(self):
        if os.path.exists(self.csv_path):
            os.remove(self.csv_path)

    def test_remove_duplicates(self):
        cleaner = DataCleaner(self.csv_path)
        before = len(cleaner.df)
        removed = cleaner.remove_duplicates()
        after = len(cleaner.df)
        self.assertLess(after, before)
        self.assertGreater(removed, 0)

    def test_fill_numeric_missing(self):
        cleaner = DataCleaner(self.csv_path)
        filled = cleaner.fill_numeric_missing()
        self.assertGreater(filled, 0)
        numeric_cols = cleaner.df.select_dtypes(include=['number']).columns
        for col in numeric_cols:
            self.assertEqual(cleaner.df[col].isnull().sum(), 0)

    def test_fill_text_missing(self):
        cleaner = DataCleaner(self.csv_path)
        filled = cleaner.fill_text_missing()
        self.assertGreaterEqual(filled, 0)

    def test_get_report(self):
        cleaner = DataCleaner(self.csv_path)
        cleaner.remove_duplicates()
        report = cleaner.get_report()
        self.assertIn('original_rows', report)
        self.assertIn('final_rows', report)
        self.assertIn('actions_performed', report)


class AISummaryTestCase(TestCase):
    """AI summary graceful fallback tests."""

    class DummyAnalyzer:
        df = pd.DataFrame({'a': [1, 2, 3], 'b': [4, 5, 6]})

    @patch('analytics.ai_summary.config', return_value='')
    def test_missing_api_key(self, mock_config):
        from analytics.ai_summary import generate_ai_summary
        result = generate_ai_summary(self.DummyAnalyzer())
        self.assertIn('API Key missing', result)

    @patch('analytics.ai_summary.Groq', side_effect=RuntimeError('secret-error'))
    @patch('analytics.ai_summary.config')
    def test_api_error_hides_internal_exception(self, mock_config, mock_groq):
        mock_config.side_effect = (
            lambda key, default='', **kw: 'dummy-key'
            if key == 'GROQ_API_KEY'
            else default
        )
        from analytics.ai_summary import generate_ai_summary
        result = generate_ai_summary(self.DummyAnalyzer())
        self.assertIn('temporarily unavailable', result)
        self.assertNotIn('secret-error', result)


class SecurityCheckerTestCase(TestCase):
    """Security checker edge cases."""

    def test_invalid_path_returns_false(self):
        from analytics.security_checker import SecurityChecker
        ok, msg = SecurityChecker().check_image_safety(
            '/nonexistent/path/image.jpg'
        )
        self.assertFalse(ok)

    def test_corrupt_image_rejected(self):
        from analytics.security_checker import SecurityChecker

        f = tempfile.NamedTemporaryFile(suffix='.jpg', delete=False)
        f.write(b'this is not an image')
        f.close()
        try:
            checker = SecurityChecker()
            with patch.object(
                SecurityChecker, '_load_image_models', return_value=None
            ):
                ok, msg = checker.check_image_safety(f.name)
            self.assertFalse(ok)
        finally:
            if os.path.exists(f.name):
                os.remove(f.name)