import { createApp } from 'vue'
import 'leaflet/dist/leaflet.css'
import './style.css'
import App from './App.vue'
import mapPalette from './map-palette.json'

for (const [name, color] of Object.entries(mapPalette)) {
  document.documentElement.style.setProperty(`--${name}`, color)
}

createApp(App).mount('#app')
