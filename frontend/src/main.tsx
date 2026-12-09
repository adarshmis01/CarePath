import React from 'react';
import {createRoot} from 'react-dom/client';
import App from './App';
import PortfolioApp from './PortfolioApp';

const RootApp=import.meta.env.VITE_CAREPATH_PUBLIC==='1'?PortfolioApp:App;
createRoot(document.getElementById('root')!).render(<React.StrictMode><RootApp/></React.StrictMode>);
