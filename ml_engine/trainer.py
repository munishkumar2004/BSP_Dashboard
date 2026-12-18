import logging
import os

import joblib
import pandas as pd
from django.conf import settings
from sklearn.ensemble import (
    RandomForestClassifier,
    RandomForestRegressor,
)
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.metrics import accuracy_score, r2_score
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder
from xgboost import XGBClassifier, XGBRegressor

logger = logging.getLogger(__name__)

MIN_TRAINING_ROWS = 5


class ModelTrainer:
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
        self.df = self.df.loc[
            :, ~self.df.columns.str.contains('^Unnamed')
        ]

    def preprocess(self):
        df = self.df.copy()

        # Drop very high-cardinality text columns
        for col in list(df.columns):
            if not pd.api.types.is_numeric_dtype(df[col]):
                if df[col].nunique() > 50:
                    df = df.drop(columns=[col])

        # Sample large datasets
        if len(df) > 10000:
            df = df.sample(n=10000, random_state=42)

        # Missing values
        for col in df.columns:
            if pd.api.types.is_numeric_dtype(df[col]):
                mean_val = df[col].mean()
                if pd.isna(mean_val):
                    df[col] = df[col].fillna(0)
                else:
                    df[col] = df[col].fillna(mean_val)
            else:
                df[col] = df[col].fillna('Unknown')

        # Encode text columns
        label_encoders = {}
        for col in df.columns:
            if not pd.api.types.is_numeric_dtype(df[col]):
                le = LabelEncoder()
                df[col] = le.fit_transform(df[col].astype(str))
                label_encoders[col] = le

        return df

    def train(self, target_col=None):
        df = self.preprocess()

        if len(df.columns) < 2:
            return None, "At least 2 columns are required for training."

        if len(df) < MIN_TRAINING_ROWS:
            return (
                None,
                f"Not enough rows for training. Need at least {MIN_TRAINING_ROWS}.",
            )

        # Target column validation
        if target_col:
            if target_col not in df.columns:
                return None, "Selected target column was not found in the dataset."
            y = df[target_col]
            X = df.drop(columns=[target_col])
            actual_target = target_col
        else:
            X = df.iloc[:, :-1]
            y = df.iloc[:, -1]
            actual_target = df.columns[-1]

        if X.shape[1] == 0:
            return None, "No feature columns available for training."

        try:
            X_train, X_test, y_train, y_test = train_test_split(
                X, y, test_size=0.2, random_state=42
            )
        except Exception:
            logger.exception("Train/test split failed")
            return None, "Unable to split dataset for training."

        unique_values = y.nunique()
        if unique_values <= 1:
            return None, "Target column has only one unique value."

        if unique_values <= 10:
            algorithms = {
                'Random Forest': RandomForestClassifier(
                    n_estimators=50, random_state=42, n_jobs=-1
                ),
                'XGBoost': XGBClassifier(
                    n_estimators=50,
                    random_state=42,
                    eval_metric='logloss',
                    n_jobs=-1,
                ),
                'Logistic Regression': LogisticRegression(max_iter=1000),
            }
            problem_type = "Classification"
            metric_name = "Accuracy"
        else:
            algorithms = {
                'Linear Regression': LinearRegression(),
                'Random Forest': RandomForestRegressor(
                    n_estimators=50, random_state=42, n_jobs=-1
                ),
                'XGBoost': XGBRegressor(
                    n_estimators=50, random_state=42, n_jobs=-1
                ),
            }
            problem_type = "Regression"
            metric_name = "R2 Score"

        best_model = None
        best_score = -float('inf')
        best_algo_name = ""
        all_results = {}

        for name, model in algorithms.items():
            try:
                model.fit(X_train, y_train)
                preds = model.predict(X_test)

                if problem_type == "Classification":
                    score = accuracy_score(y_test, preds)
                else:
                    score = r2_score(y_test, preds)

                all_results[name] = round(float(score), 4)

                if score > best_score:
                    best_score = score
                    best_model = model
                    best_algo_name = name
            except Exception:
                logger.exception("Algorithm %s failed", name)
                all_results[name] = "Failed"

        if best_model is None:
            return None, "All algorithms failed during training."

        models_dir = os.path.join(settings.MEDIA_ROOT, 'models')
        os.makedirs(models_dir, exist_ok=True)
        model_path = os.path.join(models_dir, 'latest_model.pkl')
        joblib.dump(best_model, model_path)

        feature_importance = {}
        try:
            if hasattr(best_model, 'feature_importances_'):
                importance = best_model.feature_importances_
                feature_importance = dict(
                    zip(
                        X.columns,
                        [round(float(i), 4) for i in importance],
                    )
                )
                feature_importance = dict(
                    sorted(
                        feature_importance.items(),
                        key=lambda x: x[1],
                        reverse=True,
                    )
                )
        except Exception:
            logger.exception("Feature importance extraction failed")

        result = {
            'best_algorithm': best_algo_name,
            'best_score': round(float(best_score), 4),
            'problem_type': problem_type,
            'metric_name': metric_name,
            'all_results': all_results,
            'feature_importance': feature_importance,
            'target_column': actual_target,
        }

        return result, None