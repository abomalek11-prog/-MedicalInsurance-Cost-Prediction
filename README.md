# InsuraVision AI - Medical Insurance Cost Prediction

InsuraVision AI is a modern web application that uses Machine Learning to predict annual medical insurance costs based on individual demographics and health factors.

## 🚀 Features

- **AI-Powered Predictions**: Uses a Linear Regression model trained on medical insurance data.
- **Modern UI**: Built with Next.js, Tailwind CSS, and Lucide icons for a premium feel.
- **FastAPI Backend**: High-performance Python backend for serving ML predictions.
- **Real-time Validation**: Interactive form with immediate feedback.

## 🛠️ Tech Stack

- **Frontend**: Next.js (TypeScript), Tailwind CSS.
- **Backend**: FastAPI (Python), Pandas, Scikit-learn, Joblib.
- **Deployment**: Vercel (Frontend), Render (Backend).

## 📦 Installation & Setup

### Backend

1. Navigate to the backend directory:
   ```bash
   cd backend
   ```
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Start the API server:
   ```bash
   python main.py
   ```

### Frontend

1. Navigate to the frontend directory:
   ```bash
   cd frontend
   ```
2. Install dependencies:
   ```bash
   npm install
   ```
3. Set up environment variables:
   Create a `.env.local` file:
   ```env
   NEXT_PUBLIC_API_URL=http://localhost:8000
   ```
4. Start the development server:
   ```bash
   npm run dev
   ```

## 🌐 Deployment

The project is structured to be deployed easily:
- **Frontend**: Deploy the `frontend` folder to Vercel.
- **Backend**: Deploy the root or `backend` folder to Render/Railway.

---
*Developed as part of the Medical Insurance Cost Prediction project.*