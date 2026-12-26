import React from 'react';
import {createRoot} from 'react-dom/client';
import App from '../src/App';
import './style.css';
class DesktopBoundary extends React.Component<{children:React.ReactNode},{error:string}>{state={error:''};static getDerivedStateFromError(e:any){return{error:String(e?.stack||e)}}render(){return this.state.error?<main><h1>Ошибка интерфейса PumpLab</h1><pre style={{whiteSpace:'pre-wrap'}}>{this.state.error}</pre><p>Рабочие данные хранятся в PumpLab-data; закройте и повторно запустите приложение.</p></main>:this.props.children}}
createRoot(document.getElementById('root')!).render(<DesktopBoundary><App/></DesktopBoundary>);
window.addEventListener('load',()=>requestAnimationFrame(()=>requestAnimationFrame(()=>window.dispatchEvent(new Event('resize')))));
