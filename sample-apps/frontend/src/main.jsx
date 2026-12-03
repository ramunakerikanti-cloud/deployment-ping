import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App.jsx';
import './style.css';

// Do not wrap App in React.StrictMode here: Keycloak's adapter is initialized
// once per page and its init() method must not be called twice in development.
ReactDOM.createRoot(document.getElementById('root')).render(<App />);
