/**
 * Facturación: los cobros del periodo en el formato que pide Contabilidad.
 * Muestra el resumen y una vista previa; el Excel trae todos los renglones.
 */
import { useEffect, useState } from 'react';

import { treasuryApi } from '../api/client';
import { Alert, Spinner } from './ui';
import { fechaLocal, mxn } from '../utils/format';

const COLUMNAS = [
  ['fecha', 'Fecha'], ['cliente', 'Cliente'], ['concepto', 'Concepto'], ['producto', 'Producto'],
  ['cantidad', 'Cantidad'], ['precio', 'Precio'], ['subtotal', 'Subtotal'], ['descuento', 'Descuento'],
  ['iva', 'IVA'], ['otros_impuestos', 'Otros impuestos'], ['total', 'Total'],
  ['metodo_pago', 'Método de pago'], ['folio', 'Folio'], ['estatus', 'Estatus'],
];
const NUMERICAS = new Set(['precio', 'subtotal', 'descuento', 'iva', 'otros_impuestos', 'total']);

const ATAJOS = [
  ['hoy', 'Hoy'], ['ayer', 'Ayer'], ['semana', 'Últimos 7 días'], ['mes', 'Este mes'],
];

function rango(clave) {
  const fin = new Date();
  const ini = new Date();
  if (clave === 'ayer') { ini.setDate(ini.getDate() - 1); fin.setDate(fin.getDate() - 1); }
  if (clave === 'semana') ini.setDate(ini.getDate() - 6);
  if (clave === 'mes') ini.setDate(1);
  return { start: fechaLocal(ini), end: fechaLocal(fin) };
}

export default function FacturacionCard() {
  const [{ start, end }, setPeriodo] = useState(() => rango('hoy'));
  const [datos, setDatos] = useState(null);
  const [error, setError] = useState('');
  const [cargando, setCargando] = useState(true);
  const [bajando, setBajando] = useState(false);

  useEffect(() => {
    if (!start || !end) return undefined;
    let vigente = true;
    setCargando(true);
    setError('');
    treasuryApi.facturacion({ start, end, limite: 10 })
      .then((d) => vigente && setDatos(d))
      .catch((e) => vigente && (setDatos(null), setError(e.message || 'No se pudo consultar la facturación')))
      .finally(() => vigente && setCargando(false));
    return () => { vigente = false; };
  }, [start, end]);

  async function exportar() {
    setBajando(true);
    setError('');
    try {
      await treasuryApi.facturacionExcel({ start, end });
    } catch (e) {
      setError(e.message || 'No se pudo generar el Excel');
    } finally {
      setBajando(false);
    }
  }

  const filas = datos?.filas || [];
  const restantes = datos ? datos.renglones - filas.length : 0;
  const caja = 'rounded border border-outline-variant/40 bg-surface-container-low px-4 py-3';

  return (
    <section className="rounded-lg border border-outline-variant/40 bg-surface-container-lowest shadow-card">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-outline-variant/40 px-5 py-4">
        <div>
          <h2 className="text-label-md uppercase tracking-wider text-primary">Facturación</h2>
          <p className="mt-0.5 text-body-md text-outline">Cobros del periodo en el formato de Contabilidad.</p>
        </div>
        <button
          onClick={exportar}
          disabled={bajando || cargando || !datos?.renglones}
          className="rounded bg-primary-container px-4 py-2 text-label-md text-on-primary transition hover:opacity-90 disabled:opacity-50"
        >
          {bajando ? 'Generando…' : 'Exportar Excel'}
        </button>
      </div>

      <div className="flex flex-wrap items-end gap-3 px-5 pt-4">
        <div className="flex overflow-hidden rounded border border-outline-variant bg-surface-container-lowest">
          {ATAJOS.map(([k, t]) => (
            <button
              key={k}
              onClick={() => setPeriodo(rango(k))}
              className="px-3 py-1.5 text-label-md text-on-surface-variant transition hover:bg-surface-container-low"
            >
              {t}
            </button>
          ))}
        </div>
        <label className="text-label-sm text-on-surface-variant">
          Del
          <input type="date" value={start} max={end} onChange={(e) => setPeriodo({ start: e.target.value, end })}
            className="ml-2 rounded border border-outline-variant bg-surface-container-lowest px-2 py-1 text-body-md" />
        </label>
        <label className="text-label-sm text-on-surface-variant">
          Al
          <input type="date" value={end} min={start} onChange={(e) => setPeriodo({ start, end: e.target.value })}
            className="ml-2 rounded border border-outline-variant bg-surface-container-lowest px-2 py-1 text-body-md" />
        </label>
      </div>

      <div className="space-y-4 px-5 py-4">
        {error && <Alert tone="error">{error}</Alert>}
        {cargando && <Spinner />}
        {!cargando && datos && (
          <>
            <div className="grid gap-3 sm:grid-cols-4">
              <div className={caja}><p className="text-label-sm uppercase text-on-surface-variant">Renglones</p><p className="font-mono text-title-md">{datos.renglones}</p></div>
              <div className={caja}><p className="text-label-sm uppercase text-on-surface-variant">Subtotal</p><p className="font-mono text-title-md">{mxn(datos.subtotal)}</p></div>
              <div className={caja}><p className="text-label-sm uppercase text-on-surface-variant">IVA 16%</p><p className="font-mono text-title-md">{mxn(datos.iva)}</p></div>
              <div className={caja}>
                <p className="text-label-sm uppercase text-on-surface-variant">Total</p>
                <p className="font-mono text-title-md">{mxn(datos.total)}</p>
                {datos.por_validar > 0 && <p className="text-label-sm text-amber-700">{datos.por_validar} por validar</p>}
              </div>
            </div>

            {filas.length === 0 ? (
              <p className="py-6 text-center text-body-md text-outline">No hay cobros en este periodo.</p>
            ) : (
              <div className="overflow-x-auto rounded border border-outline-variant/40">
                <table className="min-w-full text-body-md">
                  <thead className="bg-surface-container-low text-label-sm uppercase text-on-surface-variant">
                    <tr>
                      {COLUMNAS.map(([k, t]) => (
                        <th key={k} className={`whitespace-nowrap px-3 py-2 ${NUMERICAS.has(k) ? 'text-right' : 'text-left'}`}>{t}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-outline-variant/30">
                    {filas.map((f, i) => (
                      <tr key={i} className={f.estatus === 'Por validar' ? 'bg-amber-50' : ''}>
                        {COLUMNAS.map(([k]) => (
                          <td key={k} className={`whitespace-nowrap px-3 py-2 ${NUMERICAS.has(k) ? 'text-right font-mono' : ''}`}>
                            {NUMERICAS.has(k) ? mxn(f[k]) : f[k] ?? ''}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {restantes > 0 && (
              <p className="text-label-md text-outline">Vista previa de 10 renglones · faltan {restantes} más, vienen completos en el Excel.</p>
            )}
          </>
        )}
      </div>
    </section>
  );
}
