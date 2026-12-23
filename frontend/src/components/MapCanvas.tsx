import { Map as GlMap, setWorkerUrl, type GeoJSONSource } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import { useEffect, useRef, useState } from 'react'
import type { Craft, CraftDetail, Formation } from '../api'
import { lang, tr } from '../i18n'

setWorkerUrl(workerUrl)

const ATTRIBUTION = '<a href="https://adsb.lol">adsb.lol</a> (ODbL) · <a href="https://openwaters.io/ais/">Open Waters AIS</a> (ODbL) · <a href="https://www.aishub.net">AISHub</a> · Fintraffic / <a href="https://www.digitraffic.fi">digitraffic.fi</a> (CC BY 4.0)'

type Geo = { type: 'FeatureCollection'; features: object[] }
const collection = (features: object[]): Geo => ({ type: 'FeatureCollection', features })
const line = (coords: number[][], properties = {}) => ({ type: 'Feature', properties, geometry: { type: 'LineString', coordinates: coords } })
const NM_DEG = 1 / 60

/** Keeps a track that crosses the date line continuous, so it does not cut across the whole world. */
function unwrap(points: { lat: number; lon: number }[]): number[][] {
  let prev = points[0]?.lon ?? 0
  return points.map(({ lat, lon }) => { prev += ((lon - prev + 540) % 360) - 180; return [prev, lat] })
}

function circle(lon: number, lat: number, nm: number) {
  const k = Math.max(0.05, Math.cos((lat * Math.PI) / 180))
  const ring = Array.from({ length: 33 }, (_, i) => [lon + (nm * NM_DEG * Math.cos((i / 16) * Math.PI)) / k, lat + nm * NM_DEG * Math.sin((i / 16) * Math.PI)])
  return { type: 'Feature', properties: {}, geometry: { type: 'Polygon', coordinates: [ring] } }
}

function arrow(color: string, sea: boolean): ImageData {
  const c = Object.assign(document.createElement('canvas'), { width: 32, height: 32 }).getContext('2d')!
  c.fillStyle = color
  c.strokeStyle = '#04090d'
  c.lineWidth = 2
  c.beginPath()
  const shape = sea ? [[16, 3], [22, 12], [22, 28], [10, 28], [10, 12]] : [[16, 2], [27, 29], [16, 22], [5, 29]]
  shape.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y)))
  c.closePath()
  c.fill()
  c.stroke()
  return c.getImageData(0, 0, 32, 32)
}

/** Zoom level that fits the globe inside the ring. */
const homeZoom = (el: HTMLElement) => 2.15 + Math.log2(Math.min(el.clientHeight * 0.84, el.clientWidth * 0.92) / 756)

/** Recolours the stock dark basemap to the console palette and keeps labels in one language. */
function tint(map: GlMap) {
  for (const layer of map.getStyle().layers) {
    if (layer.type === 'background') map.setPaintProperty(layer.id, 'background-color', '#0b1d26')
    if (layer.id === 'water') map.setPaintProperty(layer.id, 'fill-color', '#050d13')
    if (layer.id.startsWith('boundary')) map.setPaintProperty(layer.id, 'line-color', '#24505f')
    if (layer.type !== 'symbol') continue
    if (layer.id === 'place_state') map.setLayoutProperty(layer.id, 'visibility', 'none')
    else if (layer.id.startsWith('place')) {
      map.setLayoutProperty(layer.id, 'text-field', ['coalesce', ['get', `name:${lang}`], ['get', 'name:latin'], ['get', 'name']])
      map.setPaintProperty(layer.id, 'text-color', '#7fa3ad')
      map.setPaintProperty(layer.id, 'text-halo-color', '#04090d')
    }
  }
}

function addLayers(map: GlMap) {
  for (const [name, color] of [['civil', '#5fe3f0'], ['mil', '#ffb454']] as const) {
    map.addImage(`air-${name}`, arrow(color, false), { pixelRatio: 2 })
    map.addImage(`sea-${name}`, arrow(color, true), { pixelRatio: 2 })
  }
  for (const id of ['cone', 'track', 'path', 'groups', 'craft']) map.addSource(id, { type: 'geojson', data: collection([]) as never })
  map.addLayer({ id: 'cone', type: 'fill', source: 'cone', paint: { 'fill-color': '#5fe3f0', 'fill-opacity': 0.05 } })
  map.addLayer({ id: 'groups', type: 'line', source: 'groups', paint: { 'line-color': '#ffb454', 'line-width': 1.5, 'line-opacity': 0.8 } })
  map.addLayer({ id: 'track', type: 'line', source: 'track', paint: { 'line-color': '#d5eef2', 'line-width': 2 } })
  map.addLayer({ id: 'path', type: 'line', source: 'path', paint: { 'line-color': '#5fe3f0', 'line-width': 2, 'line-dasharray': [2, 2] } })
  map.addLayer({ id: 'craft', type: 'symbol', source: 'craft', layout: { 'icon-image': ['get', 'icon'], 'icon-rotate': ['get', 'course'], 'icon-rotation-alignment': 'map',
    'icon-allow-overlap': true, 'icon-size': ['interpolate', ['linear'], ['zoom'], 1, 0.55, 6, 1] } })
}

type Props = { craft: Craft[]; detail?: CraftDetail; formations: Formation[]; home: boolean; onPick: (c: { kind: string; ident: string }) => void }

export function MapCanvas({ craft, detail, formations, home, onPick }: Props) {
  const host = useRef<HTMLDivElement>(null)
  const map = useRef<GlMap>(null)
  const pick = useRef(onPick)
  const [ready, setReady] = useState(false)
  const [error, setError] = useState('')
  pick.current = onPick

  useEffect(() => {
    let m: GlMap
    try {
      m = new GlMap({ container: host.current!, style: 'https://tiles.openfreemap.org/styles/dark', center: [33, 38], zoom: homeZoom(host.current!), attributionControl: { compact: true, customAttribution: ATTRIBUTION } })
    } catch {
      setError(tr('The map could not load: WebGL may be off in this browser. The lists still work.'))
      return
    }
    map.current = m
    m.on('style.load', () => { m.setProjection({ type: 'globe' }); tint(m); addLayers(m); setReady(true) })
    m.on('click', 'craft', (e) => { const p = e.features?.[0]?.properties; if (p) pick.current({ kind: p.kind, ident: p.ident }) })
    m.on('mouseenter', 'craft', () => { m.getCanvas().style.cursor = 'pointer' })
    m.on('mouseleave', 'craft', () => { m.getCanvas().style.cursor = '' })
    return () => m.remove()
  }, [])

  const put = (id: string, features: object[]) => (map.current?.getSource(id) as GeoJSONSource | undefined)?.setData(collection(features) as never)

  useEffect(() => {
    if (ready) put('craft', craft.map((c) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [c.lon, c.lat] },
      properties: { kind: c.kind, ident: c.ident, course: c.course ?? 0, icon: `${c.kind}-${c.military ? 'mil' : 'civil'}` } })))
  }, [craft, ready])

  useEffect(() => {
    if (!ready) return
    const here = detail ? [detail.craft] : []
    put('track', detail ? [line(unwrap([...detail.track, ...here]))] : [])
    put('path', detail?.prediction.length ? [line(unwrap([...here, ...detail.prediction]))] : [])
    put('cone', detail?.prediction.filter((p) => p.minute % 3 === 0).map((p) => circle(p.lon, p.lat, p.radius_nm)) ?? [])
  }, [detail, ready])

  useEffect(() => {
    if (ready && home) map.current?.flyTo({ center: [33, 38], zoom: homeZoom(host.current!) })
  }, [home, ready])

  const focus = detail && `${detail.craft.kind}/${detail.craft.ident}`
  useEffect(() => {
    if (ready && detail && !home) map.current?.flyTo({ center: [detail.craft.lon, detail.craft.lat], zoom: Math.max(map.current.getZoom(), 5.5) })
  }, [focus, ready])

  useEffect(() => {
    if (ready) put('groups', formations.map((g) => line(unwrap(g.members))))
  }, [formations, ready])

  return <div className="map" ref={host} role="region" aria-label={tr('Live map of aircraft and ships')}>{error && <p className="note bad">{error}</p>}</div>
}
