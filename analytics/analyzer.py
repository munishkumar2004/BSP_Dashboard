import logging
import warnings

import pandas as pd
import plotly.express as px
import plotly.io as pio

logger = logging.getLogger(__name__)

# Pandas 2.0+ supports format="mixed"; older versions do not.
try:
    _PANDAS_MAJOR = int(pd.__version__.split('.')[0])
except Exception:
    _PANDAS_MAJOR = 1
PANDAS_GE_20 = _PANDAS_MAJOR >= 2


def _to_datetime(series, errors="raise"):
    """Version-safe pd.to_datetime wrapper without UserWarning clutter."""
    kwargs = {"errors": errors}
    if PANDAS_GE_20:
        kwargs["format"] = "mixed"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        return pd.to_datetime(series, **kwargs)


# 🟢 Common layout settings for all charts (Dark Theme & Transparent Background)
CHART_LAYOUT = dict(
    template="plotly_dark",
    paper_bgcolor='rgba(0,0,0,0)',
    plot_bgcolor='rgba(0,0,0,0)',
    font=dict(color='#e2e8f0')
)

# Common Plotly HTML options:
# - include_plotlyjs="cdn" => avoids embedding 3MB inline JS in every chart
PLOTLY_HTML_OPTIONS = dict(
    full_html=False,
    include_plotlyjs="cdn",
)


class DataAnalyzer:
    def __init__(self, file_path):
        file_path_str = str(file_path).lower()

        if file_path_str.endswith('.csv'):
            try:
                self.df = pd.read_csv(file_path, on_bad_lines='skip')
            except UnicodeDecodeError:
                # Fallback for non-UTF8 CSVs
                self.df = pd.read_csv(
                    file_path,
                    on_bad_lines='skip',
                    encoding='latin-1',
                )
        else:
            self.df = pd.read_excel(file_path)

        # 🟢 Drop all 'Unnamed' columns (0, 1, 2, ...)
        self.df = self.df.loc[:, ~self.df.columns.str.contains('^Unnamed')]

    # ------------------------------------------------------------------
    # Internal helper: safe + fast datetime column detection
    # ------------------------------------------------------------------
    def _is_datetime_column(self, series):
        sample = series.dropna().head(10)
        if sample.empty:
            return False
        try:
            _to_datetime(sample, errors="raise")
            return True
        except (ValueError, TypeError, OverflowError):
            return False
        except Exception:
            return False

    # ------------------------------------------------------------------
    # Summary / preview methods
    # ------------------------------------------------------------------
    def get_summary(self):
        return self.df.describe().to_dict()

    def get_head(self):
        # Show up to 50 columns and 20 rows
        df_head = self.df.iloc[:, :50].head(20).copy()
        df_head.index = df_head.index + 1
        return df_head.to_html(
            classes='table table-hover',
            border=0,
            justify='left'
        )

    def get_pdf_table(self):
        # For PDF: first 6 columns and 10 rows
        df_pdf = self.df.iloc[:10, :6].copy()
        df_pdf.index = df_pdf.index + 1
        return df_pdf.to_html(
            classes='pdf-table', border=1, justify='left'
        )

    def get_columns(self):
        return list(self.df.columns)

    # ------------------------------------------------------------------
    # Charts
    # ------------------------------------------------------------------
    def get_chart(self):
        numeric_df = self.df.select_dtypes(include=['number'])
        if len(numeric_df.columns) >= 2:
            fig = px.scatter(
                numeric_df,
                x=numeric_df.columns[0],
                y=numeric_df.columns[1],
                title="Scatter Plot"
            )
            fig.update_layout(**CHART_LAYOUT)
            return pio.to_html(fig, **PLOTLY_HTML_OPTIONS)
        return None

    def get_time_series_chart(self):
        date_cols = [
            col for col in self.df.columns
            if (
                self.df[col].dtype == 'object'
                or pd.api.types.is_string_dtype(self.df[col])
            ) and self._is_datetime_column(self.df[col])
        ]

        if not date_cols:
            return None

        date_col = date_cols[0]
        numeric_cols = list(self.df.select_dtypes(include=['number']).columns)

        if not numeric_cols:
            return None

        try:
            df_copy = self.df.copy()
            df_copy[date_col] = _to_datetime(
                df_copy[date_col],
                errors="coerce",
            )
            df_copy = df_copy.dropna(subset=[date_col])
            df_copy = df_copy.sort_values(date_col)

            if df_copy.empty:
                return None

            fig = px.line(
                df_copy,
                x=date_col,
                y=numeric_cols[0],
                title=f"{numeric_cols[0]} Trend over {date_col}"
            )
            fig.update_layout(**CHART_LAYOUT)
            return pio.to_html(fig, **PLOTLY_HTML_OPTIONS)
        except Exception:
            logger.exception("Failed to build time series chart")
            return None

    def get_correlation_heatmap(self):
        numeric_df = self.df.select_dtypes(include=['number'])
        if len(numeric_df.columns) < 2:
            return None
        try:
            corr = numeric_df.corr()
            fig = px.imshow(
                corr,
                text_auto=True,
                aspect="auto",
                title="Correlation Heatmap",
                color_continuous_scale='RdBu_r'
            )
            fig.update_layout(**CHART_LAYOUT)
            return pio.to_html(fig, **PLOTLY_HTML_OPTIONS)
        except Exception:
            logger.exception("Failed to build correlation heatmap")
            return None

    def get_data_quality(self):
        total_cells = self.df.shape[0] * self.df.shape[1]
        missing_cells = int(self.df.isnull().sum().sum())
        missing_pct = (
            round((missing_cells / total_cells) * 100, 2)
            if total_cells > 0
            else 0
        )

        return {
            'total_rows': len(self.df),
            'total_columns': len(self.df.columns),
            'missing_values': missing_cells,
            'missing_percentage': missing_pct,
            'duplicate_rows': int(self.df.duplicated().sum()),
            'quality_score': round(100 - missing_pct, 2)
        }

    def get_text_analysis(self):
        text_cols = []
        for col in self.df.columns:
            if not pd.api.types.is_numeric_dtype(self.df[col]):
                if not self._is_datetime_column(self.df[col]):
                    text_cols.append(col)

        if not text_cols:
            return None

        col = text_cols[0]
        value_counts = self.df[col].value_counts().head(10)

        if value_counts.empty:
            return None

        try:
            fig_pie = px.pie(
                values=value_counts.values,
                names=value_counts.index.astype(str),
                title=f"Top Categories in '{col}'"
            )
            fig_pie.update_layout(**CHART_LAYOUT)
            pie_html = pio.to_html(fig_pie, **PLOTLY_HTML_OPTIONS)

            fig_bar = px.bar(
                x=value_counts.index.astype(str),
                y=value_counts.values,
                title=f"Frequency of '{col}'",
                labels={'x': col, 'y': 'Count'}
            )
            fig_bar.update_layout(**CHART_LAYOUT)
            bar_html = pio.to_html(fig_bar, **PLOTLY_HTML_OPTIONS)

            return {
                'column_name': col,
                'pie_chart': pie_html,
                'bar_chart': bar_html,
                'top_values': dict(value_counts),
                'total_unique': int(self.df[col].nunique())
            }
        except Exception:
            logger.exception("Failed to build text analysis charts")
            return None

    def get_popularity_vs_danceability_chart(self):
        # NOTE: Specific to AudioDataset (Spotify-like columns)
        if 'popularity' in self.df.columns and 'danceability' in self.df.columns:
            try:
                df_sample = self.df.sample(
                    n=min(2000, len(self.df)),
                    random_state=42
                )
                fig = px.scatter(
                    df_sample,
                    x='danceability',
                    y='popularity',
                    color=(
                        'track_genre'
                        if 'track_genre' in df_sample.columns
                        else None
                    ),
                    title='Popularity vs Danceability (Sample of 2000 tracks)'
                )
                fig.update_layout(**CHART_LAYOUT)
                return pio.to_html(fig, **PLOTLY_HTML_OPTIONS)
            except Exception:
                logger.exception(
                    "Failed to build audio popularity/danceability chart"
                )
                return None
        return None