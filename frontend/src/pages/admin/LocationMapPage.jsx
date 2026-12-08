// frontend/src/pages/admin/LocationMapPage.jsx

import React, { useState, useEffect, useContext, useCallback, useMemo } from 'react';
import { AuthContext } from '../../context/AuthContext';
import { MapContainer, TileLayer, Marker, Popup, useMap } from 'react-leaflet';
import 'leaflet/dist/leaflet.css';
import L from 'leaflet';
import markerIcon2x from 'leaflet/dist/images/marker-icon-2x.png';
import markerIcon from 'leaflet/dist/images/marker-icon.png';
import markerShadow from 'leaflet/dist/images/marker-shadow.png';
import { RefreshCw, MapPin, Globe, Building2, AlertCircle } from 'lucide-react';
import api from '../../services/api';

// Usa os assets locais do Leaflet em vez de CDN externa
delete L.Icon.Default.prototype._getIconUrl;
L.Icon.Default.mergeOptions({
    iconRetinaUrl: markerIcon2x,
    iconUrl: markerIcon,
    shadowUrl: markerShadow,
});

function MapResizeFix({ locationsCount }) {
    const map = useMap();

    useEffect(() => {
        const timer = setTimeout(() => {
            map.invalidateSize();
        }, 180);
        return () => clearTimeout(timer);
    }, [map, locationsCount]);

    return null;
}

/**
 * LocationMapPage
 *
 * Architectural intent: Geospatial visualization dashboard for administrators.
 * Fetches cache-first user location metrics via centralized Axios client (`api`)
 * and delegates map rendering to React-Leaflet with local marker assets and resize invalidation.
 */
function LocationMapPage() {
    const { user } = useContext(AuthContext);
    const [locations, setLocations] = useState([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState(null);

    const fetchLocations = useCallback(async () => {
        if (!user?.token) return;
        setLoading(true);
        setError(null);

        try {
            const response = await api.get('/admin/analytics/user-locations');
            const rawList = Array.isArray(response.data) ? response.data : [];
            const validList = rawList.filter((loc) => {
                const lat = Number(loc.latitude);
                const lon = Number(loc.longitude);
                return Number.isFinite(lat) && Number.isFinite(lon);
            });
            setLocations(validList);
        } catch (e) {
            setError(e.response?.data?.message || e.message || 'Falha ao buscar localizações.');
        } finally {
            setLoading(false);
        }
    }, [user]);

    useEffect(() => {
        fetchLocations();
    }, [fetchLocations]);

    const summary = useMemo(() => {
        const cities = new Set(
            locations
                .map((l) => l.city)
                .filter((c) => c && c !== 'N/A' && c !== 'Coordenada registrada')
        );
        const states = new Set(locations.map((l) => l.state).filter((s) => s && s !== 'N/A'));
        return {
            total: locations.length,
            cities: cities.size,
            states: states.size,
        };
    }, [locations]);

    if (loading) {
        return <div className="text-center p-10 text-primary-text">Carregando dados de localização...</div>;
    }

    const mapCenter = locations.length > 0
        ? [Number(locations[0].latitude), Number(locations[0].longitude)]
        : [-14.235, -51.925];

    return (
        <div className="animate-fade-in space-y-6 text-primary-text">
            <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
                <div>
                    <h1 className="text-3xl font-bold">Mapa de Acessos</h1>
                    <p className="text-secondary-text text-sm mt-1">
                        Distribuição geográfica de docentes e discentes com geolocalização autorizada.
                    </p>
                </div>
                <button
                    onClick={fetchLocations}
                    className="flex items-center gap-2 px-4 py-2.5 bg-accent-teal text-white font-semibold rounded-xl hover:opacity-90 transition-opacity shadow-sm"
                >
                    <RefreshCw size={16} />
                    Atualizar Mapa
                </button>
            </div>

            {error && (
                <div className="bg-red-500/10 border border-red-500/40 text-red-400 p-4 rounded-xl flex items-center gap-3">
                    <AlertCircle size={20} />
                    <span>Erro ao carregar localizações: {error}</span>
                </div>
            )}

            {/* Cards de Resumo */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <div className="bg-secondary-bg border border-border-color p-4 rounded-xl flex items-center gap-4">
                    <div className="p-3 rounded-xl bg-accent-teal/15 text-accent-teal"><MapPin size={20} /></div>
                    <div>
                        <p className="text-xs uppercase tracking-wider text-secondary-text font-semibold">Usuários Mapeados</p>
                        <p className="text-2xl font-bold">{summary.total}</p>
                    </div>
                </div>
                <div className="bg-secondary-bg border border-border-color p-4 rounded-xl flex items-center gap-4">
                    <div className="p-3 rounded-xl bg-accent-purple/15 text-accent-purple"><Building2 size={20} /></div>
                    <div>
                        <p className="text-xs uppercase tracking-wider text-secondary-text font-semibold">Cidades Identificadas</p>
                        <p className="text-2xl font-bold">{summary.cities}</p>
                    </div>
                </div>
                <div className="bg-secondary-bg border border-border-color p-4 rounded-xl flex items-center gap-4">
                    <div className="p-3 rounded-xl bg-blue-500/15 text-blue-400"><Globe size={20} /></div>
                    <div>
                        <p className="text-xs uppercase tracking-wider text-secondary-text font-semibold">Estados Distintos</p>
                        <p className="text-2xl font-bold">{summary.states}</p>
                    </div>
                </div>
            </div>

            {/* Mapa Interativo */}
            <div className="bg-secondary-bg border border-border-color p-4 sm:p-6 rounded-xl shadow-md h-[520px] w-full relative">
                <MapContainer
                    center={mapCenter}
                    zoom={locations.length > 0 ? 5 : 4}
                    style={{ height: '100%', width: '100%', borderRadius: '12px', zIndex: 1 }}
                >
                    <MapResizeFix locationsCount={locations.length} />
                    <TileLayer
                        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
                    />
                    {locations.map((loc) => (
                        <Marker key={loc.user_id} position={[Number(loc.latitude), Number(loc.longitude)]}>
                            <Popup>
                                <strong>{loc.user_name}</strong><br />
                                {loc.city || 'Coordenada registrada'}{loc.state && loc.state !== 'N/A' ? `, ${loc.state}` : ''}<br />
                                {loc.country && loc.country !== 'N/A' ? loc.country : `${Number(loc.latitude).toFixed(3)}, ${Number(loc.longitude).toFixed(3)}`}
                            </Popup>
                        </Marker>
                    ))}
                </MapContainer>
            </div>

            {/* Tabela de Localizações */}
            <div className="bg-secondary-bg border border-border-color p-6 rounded-xl shadow-md">
                <h2 className="text-xl font-bold mb-4">Lista de Localizações Registradas</h2>
                {locations.length === 0 ? (
                    <div className="text-center py-10 text-secondary-text border border-dashed border-border-color rounded-xl">
                        Nenhum usuário compartilhou coordenadas de localização até o momento.
                    </div>
                ) : (
                    <div className="overflow-x-auto">
                        <table className="min-w-full divide-y divide-border-color">
                            <thead className="bg-gradient-to-r from-accent-teal/10 to-accent-purple/10 border-b border-border-color">
                                <tr>
                                    <th className="px-4 py-3 text-left text-sm font-semibold uppercase tracking-wider text-secondary-text">Usuário</th>
                                    <th className="px-4 py-3 text-left text-sm font-semibold uppercase tracking-wider text-secondary-text">Cidade</th>
                                    <th className="px-4 py-3 text-left text-sm font-semibold uppercase tracking-wider text-secondary-text">Bairro</th>
                                    <th className="px-4 py-3 text-left text-sm font-semibold uppercase tracking-wider text-secondary-text">Estado</th>
                                    <th className="px-4 py-3 text-left text-sm font-semibold uppercase tracking-wider text-secondary-text">País</th>
                                    <th className="px-4 py-3 text-left text-sm font-semibold uppercase tracking-wider text-secondary-text">Última Atualização</th>
                                </tr>
                            </thead>
                            <tbody className="divide-y divide-border-color">
                                {locations.map((loc) => (
                                    <tr key={loc.user_id} className="hover:bg-hover-bg-color transition-colors">
                                        <td className="px-4 py-4 text-sm text-primary-text font-medium">{loc.user_name}</td>
                                        <td className="px-4 py-4 text-sm text-primary-text">{loc.city || 'Coordenada registrada'}</td>
                                        <td className="px-4 py-4 text-sm text-primary-text">{loc.suburb || 'N/A'}</td>
                                        <td className="px-4 py-4 text-sm text-primary-text">{loc.state || 'N/A'}</td>
                                        <td className="px-4 py-4 text-sm text-primary-text">{loc.country || 'N/A'}</td>
                                        <td className="px-4 py-4 text-sm text-secondary-text">
                                            {loc.last_update && loc.last_update !== 'N/A'
                                                ? new Date(loc.last_update).toLocaleString('pt-BR')
                                                : 'N/A'}
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                )}
            </div>
        </div>
    );
}

export default LocationMapPage;