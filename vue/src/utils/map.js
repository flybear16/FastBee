import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import './map.css';

const OSM_TILE_URL = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
const OSM_ATTRIBUTION = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

export { L };

export function createOsmMap(el, options = {}) {
    const map = L.map(el, Object.assign({ scrollWheelZoom: true }, options));
    L.tileLayer(OSM_TILE_URL, {
        maxZoom: 19,
        attribution: OSM_ATTRIBUTION,
    }).addTo(map);
    return map;
}

export function deviceMarkerIcon(color, online) {
    return L.divIcon({
        className: 'device-marker-icon',
        html: `<span class="device-marker${online ? ' device-marker--online' : ''}" style="color:${color}"></span>`,
        iconSize: [16, 16],
        iconAnchor: [8, 8],
    });
}
