# 🏭 BSP Dashboard - Enterprise Data Analytics & AI Platform

![Django CI/CD](https://github.com/munishkumar2004/BSP_Dashboard/actions/workflows/django.yml/badge.svg)
![Python](https://img.shields.io/badge/Python-3.11-blue)
![Django](https://img.shields.io/badge/Django-5.x-green)
![MySQL](https://img.shields.io/badge/MySQL-8.x-orange)

A production-grade, full-stack data analytics platform built for **Bhilai Steel Plant (BSP)**. This application empowers users to upload various data types (Tabular, Images, Audio, Video) and leverages AI/ML to provide deep insights, automated data cleaning, and predictive modeling, along with robust security features.

## 🚀 Key Highlights

*   **Architected an enterprise-grade Data Analytics platform** using **Django and MySQL**, featuring a custom **Auto-ML engine** that dynamically evaluates algorithms (XGBoost, Random Forest) and allows users to select target variables for predictive modeling.
*   **Engineered an advanced Multimedia AI pipeline** integrating **YOLOv8** (Object Detection) and **OpenAI Whisper** (Speech-to-Text) for processing images and videos, alongside **Groq LLaMA-3** for AI-driven data summarization.
*   **Elevated code quality and production readiness** by implementing **37 automated unit tests** with a **GitHub Actions CI/CD** pipeline, integrating **Sentry** for real-time error tracking, and refactoring backend logic using DRY principles.
*   **Integrated Security & Moderation Layer:** Utilizes open-source models to detect and block NSFW content and AI-generated (Deepfake) media before analysis.

## ✨ Core Features

*   **Tabular Data Analysis:** AI-generated insights, Data Quality Reports, and interactive Plotly charts (Scatter, Time-Series, Correlation Heatmaps).
*   **Auto-ML Engine:** Automatically detects Classification/Regression, tests multiple algorithms, and outputs Feature Importance.
*   **Data Cleaning:** One-click removal of duplicates, filling missing values, and saving cleaned datasets.
*   **Multimedia Processing:**
    *   *Image:* YOLO Object Detection, OCR Text Extraction (Tesseract), Color Analysis.
    *   *Audio:* Whisper Speech-to-Text, Librosa feature extraction.
    *   *Video:* OpenCV frame extraction + YOLO + Whisper.
*   **Reporting:** Downloadable PDF reports and Email integration.
*   **Premium UI:** Modern Glassmorphism dark theme, fully responsive, with Toast notifications and async loading overlays.

## 🛠️ Tech Stack

*   **Backend:** Django, Python 3.11, MySQL
*   **Data Science & ML:** Pandas, Scikit-learn, XGBoost, Plotly
*   **Multimedia AI:** YOLOv8 (Ultralytics), OpenAI Whisper, OpenCV, Pytesseract
*   **Generative AI:** Groq API (LLaMA 3)
*   **Security:** NSFW Detector, DetectZoo (Deepfake detection)
*   **DevOps & Testing:** Git, GitHub Actions (CI/CD), Sentry, Django Test Framework
*   **Environment:** Anaconda (Conda)

## ⚙️ Local Setup Instructions

1. **Clone the repository:**
   ```bash
   git clone https://github.com/munishkumar2004/BSP_Dashboard.git
   cd BSP_Dashboard