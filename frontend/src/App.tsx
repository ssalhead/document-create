import { useState, useEffect, useCallback, useRef } from 'react';
import { FileText, PanelLeftClose, PanelRightClose, Menu } from 'lucide-react';
import type { DataSource } from './types';
import * as api from './services/api';
import SourcePanel from './components/SourcePanel';
import ReportBuilder from './components/ReportBuilder';
import ReportHistory from './components/ReportHistory';

export default function App() {
  // Data sources state (shared between panels)
  const [sources, setSources] = useState<DataSource[]>([]);
  const [selectedSourceIds, setSelectedSourceIds] = useState<string[]>([]);
  const [reportRefreshTrigger, setReportRefreshTrigger] = useState(0);

  // Panel visibility
  const [leftOpen, setLeftOpen] = useState(true);
  const [rightOpen, setRightOpen] = useState(true);
  const [mobilePanel, setMobilePanel] = useState<'left' | 'center' | 'right'>('center');

  // Resizable panels
  const [leftWidth, setLeftWidth] = useState(300);
  const [rightWidth, setRightWidth] = useState(320);
  const resizingRef = useRef<'left' | 'right' | null>(null);
  const startXRef = useRef(0);
  const startWidthRef = useRef(0);

  const fetchSources = useCallback(async () => {
    try {
      const data = await api.listSources();
      setSources(data);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    fetchSources();
  }, [fetchSources]);

  const handleToggleSource = (id: string) => {
    setSelectedSourceIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const handleReportCreated = () => {
    setReportRefreshTrigger((n) => n + 1);
  };

  // Resize handlers
  const handleMouseDown = (side: 'left' | 'right', e: React.MouseEvent) => {
    e.preventDefault();
    resizingRef.current = side;
    startXRef.current = e.clientX;
    startWidthRef.current = side === 'left' ? leftWidth : rightWidth;

    const handleMouseMove = (ev: MouseEvent) => {
      if (!resizingRef.current) return;
      const delta = ev.clientX - startXRef.current;
      if (resizingRef.current === 'left') {
        setLeftWidth(Math.max(220, Math.min(500, startWidthRef.current + delta)));
      } else {
        setRightWidth(Math.max(240, Math.min(500, startWidthRef.current - delta)));
      }
    };

    const handleMouseUp = () => {
      resizingRef.current = null;
      document.removeEventListener('mousemove', handleMouseMove);
      document.removeEventListener('mouseup', handleMouseUp);
    };

    document.addEventListener('mousemove', handleMouseMove);
    document.addEventListener('mouseup', handleMouseUp);
  };

  return (
    <div className="h-screen flex flex-col bg-gray-50 text-gray-900">
      {/* Top header */}
      <header className="flex items-center justify-between px-4 h-12 bg-white border-b border-gray-200 flex-shrink-0">
        <div className="flex items-center gap-3">
          {/* Mobile menu */}
          <div className="flex lg:hidden">
            <button
              onClick={() => setMobilePanel('left')}
              className={`px-2 py-1 text-xs rounded ${mobilePanel === 'left' ? 'bg-primary-100 text-primary-700' : 'text-gray-500'}`}
            >
              Sources
            </button>
            <button
              onClick={() => setMobilePanel('center')}
              className={`px-2 py-1 text-xs rounded ${mobilePanel === 'center' ? 'bg-primary-100 text-primary-700' : 'text-gray-500'}`}
            >
              Builder
            </button>
            <button
              onClick={() => setMobilePanel('right')}
              className={`px-2 py-1 text-xs rounded ${mobilePanel === 'right' ? 'bg-primary-100 text-primary-700' : 'text-gray-500'}`}
            >
              History
            </button>
          </div>

          {/* Desktop title */}
          <div className="hidden lg:flex items-center gap-2">
            <div className="w-7 h-7 rounded-lg bg-primary-600 flex items-center justify-center">
              <FileText size={16} className="text-white" />
            </div>
            <h1 className="text-base font-semibold text-gray-900">Report Generator</h1>
          </div>
        </div>

        {/* Desktop panel toggles */}
        <div className="hidden lg:flex items-center gap-1">
          <button
            onClick={() => setLeftOpen(!leftOpen)}
            className={`p-1.5 rounded-lg transition-colors ${
              leftOpen
                ? 'text-gray-600 hover:bg-gray-100'
                : 'text-gray-400 hover:bg-gray-100'
            }`}
            title="Toggle sources panel"
          >
            <PanelLeftClose size={18} />
          </button>
          <button
            onClick={() => setRightOpen(!rightOpen)}
            className={`p-1.5 rounded-lg transition-colors ${
              rightOpen
                ? 'text-gray-600 hover:bg-gray-100'
                : 'text-gray-400 hover:bg-gray-100'
            }`}
            title="Toggle history panel"
          >
            <PanelRightClose size={18} />
          </button>
        </div>

        {/* Mobile logo */}
        <div className="flex lg:hidden items-center gap-1.5">
          <div className="w-6 h-6 rounded-md bg-primary-600 flex items-center justify-center">
            <FileText size={12} className="text-white" />
          </div>
          <span className="text-sm font-semibold">Reports</span>
        </div>
      </header>

      {/* Main 3-panel layout */}
      <div className="flex flex-1 overflow-hidden">
        {/* LEFT panel - Sources (desktop) */}
        {leftOpen && (
          <div
            className="hidden lg:flex flex-col bg-white border-r border-gray-200 flex-shrink-0 overflow-hidden"
            style={{ width: leftWidth }}
          >
            <SourcePanel
              sources={sources}
              onSourcesChange={fetchSources}
              selectedSourceIds={selectedSourceIds}
              onToggleSource={handleToggleSource}
            />
          </div>
        )}

        {/* Left resize handle */}
        {leftOpen && (
          <div
            className="hidden lg:block w-1 cursor-col-resize hover:bg-primary-200 active:bg-primary-300 transition-colors flex-shrink-0"
            onMouseDown={(e) => handleMouseDown('left', e)}
          />
        )}

        {/* CENTER panel - Report Builder (desktop) */}
        <div className="hidden lg:flex flex-col flex-1 bg-white min-w-0 overflow-hidden">
          <ReportBuilder
            sources={sources}
            selectedSourceIds={selectedSourceIds}
            onReportCreated={handleReportCreated}
          />
        </div>

        {/* Right resize handle */}
        {rightOpen && (
          <div
            className="hidden lg:block w-1 cursor-col-resize hover:bg-primary-200 active:bg-primary-300 transition-colors flex-shrink-0"
            onMouseDown={(e) => handleMouseDown('right', e)}
          />
        )}

        {/* RIGHT panel - Report History (desktop) */}
        {rightOpen && (
          <div
            className="hidden lg:flex flex-col bg-white border-l border-gray-200 flex-shrink-0 overflow-hidden"
            style={{ width: rightWidth }}
          >
            <ReportHistory refreshTrigger={reportRefreshTrigger} />
          </div>
        )}

        {/* Mobile panels */}
        <div className="flex lg:hidden flex-col flex-1 bg-white overflow-hidden">
          {mobilePanel === 'left' && (
            <SourcePanel
              sources={sources}
              onSourcesChange={fetchSources}
              selectedSourceIds={selectedSourceIds}
              onToggleSource={handleToggleSource}
            />
          )}
          {mobilePanel === 'center' && (
            <ReportBuilder
              sources={sources}
              selectedSourceIds={selectedSourceIds}
              onReportCreated={handleReportCreated}
            />
          )}
          {mobilePanel === 'right' && (
            <ReportHistory refreshTrigger={reportRefreshTrigger} />
          )}
        </div>
      </div>
    </div>
  );
}
