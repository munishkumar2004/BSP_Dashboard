import logging

import pandas as pd

logger = logging.getLogger(__name__)


class DataCleaner:
    def __init__(self, file_path):
        if str(file_path).lower().endswith('.csv'):
            try:
                self.df = pd.read_csv(file_path, on_bad_lines='skip')
            except UnicodeDecodeError:
                self.df = pd.read_csv(
                    file_path, on_bad_lines='skip', encoding='latin-1'
                )
        else:
            self.df = pd.read_excel(file_path)

        # Drop all 'Unnamed' columns
        self.df = self.df.loc[:, ~self.df.columns.str.contains('^Unnamed')]

        self.original_shape = self.df.shape
        self.actions_performed = []

    def remove_duplicates(self):
        before = len(self.df)
        self.df = self.df.drop_duplicates()
        removed = before - len(self.df)
        if removed > 0:
            self.actions_performed.append(f"Removed {removed} duplicate rows")
        return removed

    def fill_numeric_missing(self):
        numeric_cols = self.df.select_dtypes(include=['number']).columns
        filled = 0
        for col in numeric_cols:
            missing = int(self.df[col].isnull().sum())
            if missing > 0:
                mean_val = self.df[col].mean()
                if pd.notna(mean_val):
                    self.df[col] = self.df[col].fillna(mean_val)
                    filled += missing
                else:
                    logger.warning("Column '%s' is all-NaN; mean fill skipped", col)
        if filled > 0:
            self.actions_performed.append(
                f"Filled {filled} numeric missing values with mean"
            )
        return filled

    def fill_text_missing(self):
        text_cols = self.df.select_dtypes(include=['object']).columns
        filled = 0
        for col in text_cols:
            missing = int(self.df[col].isnull().sum())
            if missing > 0:
                self.df[col] = self.df[col].fillna('Unknown')
                filled += missing
        if filled > 0:
            self.actions_performed.append(
                f"Filled {filled} text missing values with 'Unknown'"
            )
        return filled

    def drop_missing_rows(self):
        before = len(self.df)
        self.df = self.df.dropna()
        removed = before - len(self.df)
        if removed > 0:
            self.actions_performed.append(
                f"Dropped {removed} rows with missing values"
            )
        return removed

    def get_report(self):
        return {
            'original_rows': self.original_shape[0],
            'original_columns': self.original_shape[1],
            'final_rows': len(self.df),
            'final_columns': len(self.df.columns),
            'actions_performed': self.actions_performed,
        }