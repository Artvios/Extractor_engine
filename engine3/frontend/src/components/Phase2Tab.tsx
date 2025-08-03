import React, { useState, useEffect } from 'react';
import { PlayIcon, DownloadIcon, ReloadIcon, FileIcon } from '@radix-ui/react-icons';
import axios from 'axios';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8100';

interface Phase2Config {
  run_mode: 'normal' | 'manual';
  input_urls_file: string;
  crawler_config: {
    mode: 'auto' | 'manual';
    max_urls: number;
    firecrawl: {
      api_key: string;
    };
    pagination: {
      enabled: boolean;
      max_total_pages: number;
    };
    playwright: {
      enabled: boolean;
    };
  };
}

interface LogEntry {
  timestamp: string;
  level: string;
  message: string;
}

interface CrawlResult {
  url: string;
  status: string;
  bundle_id?: string;
  source?: string;
  error?: string;
}

export default function Phase2Tab() {
  const [config, setConfig] = useState<Phase2Config>({
    run_mode: 'normal',
    input_urls_file: 'phase1_urls.txt',
    crawler_config: {
      mode: 'auto',
      max_urls: 100,
      firecrawl: {
        api_key: ''
      },
      pagination: {
        enabled: true,
        max_total_pages: 30
      },
      playwright: {
        enabled: false
      }
    }
  });

  const [manualUrls, setManualUrls] = useState('');
  const [isRunning, setIsRunning] = useState(false);
  const [currentRunId, setCurrentRunId] = useState<string | null>(null);
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const [results, setResults] = useState<any>(null);
  const [socket, setSocket] = useState<WebSocket | null>(null);
  const [domainPolicies, setDomainPolicies] = useState<any[]>([]);

  // Load domain policies
  useEffect(() => {
    loadDomainPolicies();
  }, []);

  const loadDomainPolicies = async () => {
    try {
      const response = await axios.get(`${API_URL}/api/domain-policies`);
      setDomainPolicies(response.data);
    } catch (error) {
      console.error('Failed to load domain policies:', error);
    }
  };

  // Start Phase 2 run
  const startPhase2 = async () => {
    try {
      setIsRunning(true);
      setLogs([]);
      setResults(null);

      let finalConfig = { ...config };

      // Handle manual URLs
      if (config.run_mode === 'manual' && manualUrls.trim()) {
        // Save manual URLs to a temporary location
        const urls = manualUrls.split('\n').filter(u => u.trim());
        finalConfig.crawler_config.mode = 'manual';
        finalConfig.crawler_config.max_urls = Math.min(urls.length, config.crawler_config.max_urls);
        // In a real implementation, we'd upload these URLs first
      }

      // Start the run
      const response = await axios.post(`${API_URL}/api/runs/phase2`, finalConfig);
      
      const { run_id } = response.data;
      setCurrentRunId(run_id);
      
      // Connect to WebSocket for logs
      connectToLogs(run_id);
      
      // Poll for results
      pollResults(run_id);
    } catch (error: any) {
      console.error('Failed to start Phase 2:', error);
      alert(error.response?.data?.error || 'Failed to start Phase 2');
      setIsRunning(false);
    }
  };

  // Connect to WebSocket for log streaming
  const connectToLogs = (runId: string) => {
    const ws = new WebSocket(`ws://localhost:8100/runs/${runId}/logs`);
    
    ws.onmessage = (event) => {
      const logEntry = JSON.parse(event.data);
      if (logEntry.level !== 'PING') {
        setLogs(prev => [...prev, logEntry]);
      }
    };
    
    ws.onerror = (error) => {
      console.error('WebSocket error:', error);
    };
    
    ws.onclose = () => {
      setSocket(null);
    };
    
    setSocket(ws);
  };

  // Poll for results
  const pollResults = async (runId: string) => {
    const checkStatus = async () => {
      try {
        const response = await axios.get(`${API_URL}/api/runs/${runId}/phase2/results`);
        
        if (response.data.status === 'completed') {
          setResults(response.data);
          setIsRunning(false);
          if (socket) socket.close();
        } else if (response.data.status === 'failed') {
          setIsRunning(false);
          if (socket) socket.close();
        } else {
          setTimeout(checkStatus, 2000);
        }
      } catch (error) {
        console.error('Failed to check status:', error);
        setTimeout(checkStatus, 2000);
      }
    };
    
    checkStatus();
  };

  // Download archives
  const downloadArchive = async (type: 'html' | 'markdown') => {
    if (!currentRunId) return;
    
    try {
      const response = await axios.get(
        `${API_URL}/artifacts/runs/${currentRunId}/${type}.zip`,
        { responseType: 'blob' }
      );
      
      const blob = new Blob([response.data], { type: 'application/zip' });
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${currentRunId}_${type}.zip`;
      a.click();
      window.URL.revokeObjectURL(url);
    } catch (error) {
      console.error(`Failed to download ${type} archive:`, error);
    }
  };

  // Retry failed URLs
  const retryFailed = async () => {
    if (!currentRunId || !results?.summary?.by_status?.failed) return;
    
    try {
      const response = await axios.post(
        `${API_URL}/api/runs/${currentRunId}/phase2/retry`,
        { use_playwright: true }
      );
      
      alert(`Retry started with run ID: ${response.data.run_id}`);
    } catch (error) {
      console.error('Failed to retry:', error);
    }
  };

  // Cleanup WebSocket
  useEffect(() => {
    return () => {
      if (socket) socket.close();
    };
  }, [socket]);

  const LogLine = ({ log }: { log: LogEntry }) => {
    const levelColors: { [key: string]: string } = {
      INFO: 'text-blue-600',
      SUCCESS: 'text-green-600',
      ERROR: 'text-red-600',
      WARNING: 'text-yellow-600',
    };

    return (
      <div className="font-mono text-sm py-1">
        <span className="text-gray-500">{new Date(log.timestamp).toLocaleTimeString()}</span>
        {' '}
        <span className={levelColors[log.level] || 'text-gray-600'}>[{log.level}]</span>
        {' '}
        <span>{log.message}</span>
      </div>
    );
  };

  return (
    <div className="space-y-6">
      {/* Configuration */}
      <div className="bg-white p-6 rounded-lg shadow">
        <h2 className="text-xl font-semibold mb-4">Crawl Configuration</h2>
        
        {/* Input Mode */}
        <div className="mb-4">
          <label className="block text-sm font-medium text-gray-700 mb-2">
            Input Mode
          </label>
          <div className="flex gap-4">
            <label className="flex items-center">
              <input
                type="radio"
                value="normal"
                checked={config.run_mode === 'normal'}
                onChange={(e) => setConfig({ ...config, run_mode: 'normal' })}
                className="mr-2"
                disabled={isRunning}
              />
              Auto (Use Phase 1 output)
            </label>
            <label className="flex items-center">
              <input
                type="radio"
                value="manual"
                checked={config.run_mode === 'manual'}
                onChange={(e) => setConfig({ ...config, run_mode: 'manual' })}
                className="mr-2"
                disabled={isRunning}
              />
              Manual URLs
            </label>
          </div>
        </div>

        {/* Manual URLs Input */}
        {config.run_mode === 'manual' && (
          <div className="mb-4">
            <label className="block text-sm font-medium text-gray-700 mb-2">
              URLs to Crawl (one per line)
            </label>
            <textarea
              value={manualUrls}
              onChange={(e) => setManualUrls(e.target.value)}
              className="w-full h-32 px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500"
              placeholder="https://example.com/page1&#10;https://example.com/page2"
              disabled={isRunning}
            />
          </div>
        )}

        {/* Firecrawl Config */}
        <div className="grid grid-cols-2 gap-4 mb-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Firecrawl API Key
            </label>
            <input
              type="password"
              value={config.crawler_config.firecrawl.api_key}
              onChange={(e) => setConfig({
                ...config,
                crawler_config: {
                  ...config.crawler_config,
                  firecrawl: { api_key: e.target.value }
                }
              })}
              className="w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500"
              placeholder="fc-..."
              disabled={isRunning}
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Max URLs
            </label>
            <input
              type="number"
              value={config.crawler_config.max_urls}
              onChange={(e) => setConfig({
                ...config,
                crawler_config: {
                  ...config.crawler_config,
                  max_urls: parseInt(e.target.value)
                }
              })}
              className="w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500"
              min="1"
              max="10000"
              disabled={isRunning}
            />
          </div>
        </div>

        {/* Pagination Settings */}
        <div className="mb-4 p-4 bg-gray-50 rounded">
          <label className="flex items-center mb-2">
            <input
              type="checkbox"
              checked={config.crawler_config.pagination.enabled}
              onChange={(e) => setConfig({
                ...config,
                crawler_config: {
                  ...config.crawler_config,
                  pagination: {
                    ...config.crawler_config.pagination,
                    enabled: e.target.checked
                  }
                }
              })}
              className="mr-2"
              disabled={isRunning}
            />
            <span className="font-medium">Enable Pagination Detection</span>
          </label>
          
          {config.crawler_config.pagination.enabled && (
            <div className="ml-6">
              <label className="block text-sm text-gray-600 mb-1">
                Max Pages per Site
              </label>
              <input
                type="number"
                value={config.crawler_config.pagination.max_total_pages}
                onChange={(e) => setConfig({
                  ...config,
                  crawler_config: {
                    ...config.crawler_config,
                    pagination: {
                      ...config.crawler_config.pagination,
                      max_total_pages: parseInt(e.target.value)
                    }
                  }
                })}
                className="w-32 px-2 py-1 border border-gray-300 rounded"
                min="1"
                max="100"
                disabled={isRunning}
              />
            </div>
          )}
        </div>

        {/* Action Buttons */}
        <div className="flex gap-4">
          <button
            onClick={startPhase2}
            disabled={isRunning || !config.crawler_config.firecrawl.api_key}
            className={`flex items-center gap-2 px-4 py-2 rounded font-medium transition-colors ${
              isRunning || !config.crawler_config.firecrawl.api_key
                ? 'bg-gray-300 text-gray-500 cursor-not-allowed' 
                : 'bg-blue-500 text-white hover:bg-blue-600'
            }`}
          >
            <PlayIcon />
            {isRunning ? 'Running...' : 'Start Crawl'}
          </button>
        </div>
      </div>

      {/* Results Summary */}
      {results && (
        <div className="bg-white p-6 rounded-lg shadow">
          <h2 className="text-xl font-semibold mb-4">Crawl Results</h2>
          
          {/* Metrics Grid */}
          <div className="grid grid-cols-4 gap-4 mb-6">
            <div className="bg-gray-50 p-4 rounded">
              <div className="text-2xl font-bold text-blue-600">
                {results.metrics?.total_processed || 0}
              </div>
              <div className="text-sm text-gray-600">URLs Processed</div>
            </div>
            <div className="bg-gray-50 p-4 rounded">
              <div className="text-2xl font-bold text-green-600">
                {results.metrics?.successful || 0}
              </div>
              <div className="text-sm text-gray-600">Successful</div>
            </div>
            <div className="bg-gray-50 p-4 rounded">
              <div className="text-2xl font-bold text-red-600">
                {results.metrics?.failed || 0}
              </div>
              <div className="text-sm text-gray-600">Failed</div>
            </div>
            <div className="bg-gray-50 p-4 rounded">
              <div className="text-2xl font-bold text-purple-600">
                ${results.metrics?.total_cost || '0.00'}
              </div>
              <div className="text-sm text-gray-600">Total Cost</div>
            </div>
          </div>

          {/* Bundle Stats */}
          {results.metrics?.bundle_stats && (
            <div className="mb-6 p-4 bg-blue-50 rounded">
              <h3 className="font-semibold mb-2">Content Bundles</h3>
              <div className="grid grid-cols-3 gap-4 text-sm">
                <div>
                  <span className="font-medium">Total Bundles:</span> {results.metrics.bundle_stats.total_bundles}
                </div>
                <div>
                  <span className="font-medium">Total Size:</span> {results.metrics.bundle_stats.total_size_mb} MB
                </div>
                <div>
                  <span className="font-medium">Unique Domains:</span> {results.metrics.bundle_stats.unique_domains}
                </div>
              </div>
            </div>
          )}

          {/* Download Options */}
          <div className="flex gap-4">
            <button
              onClick={() => downloadArchive('html')}
              className="flex items-center gap-2 px-4 py-2 rounded font-medium bg-green-500 text-white hover:bg-green-600 transition-colors"
            >
              <DownloadIcon />
              Download HTML Archive
            </button>
            <button
              onClick={() => downloadArchive('markdown')}
              className="flex items-center gap-2 px-4 py-2 rounded font-medium bg-green-500 text-white hover:bg-green-600 transition-colors"
            >
              <DownloadIcon />
              Download Markdown Archive
            </button>
            {results.summary?.by_status?.failed > 0 && (
              <button
                onClick={retryFailed}
                className="flex items-center gap-2 px-4 py-2 rounded font-medium bg-orange-500 text-white hover:bg-orange-600 transition-colors"
              >
                <ReloadIcon />
                Retry Failed ({results.summary.by_status.failed})
              </button>
            )}
          </div>
        </div>
      )}

      {/* Domain Policies */}
      <div className="bg-white p-6 rounded-lg shadow">
        <h2 className="text-xl font-semibold mb-4">Domain Policies</h2>
        <div className="text-sm text-gray-600 mb-4">
          Configure custom fetching strategies for specific domains
        </div>
        
        {domainPolicies.length > 0 ? (
          <div className="space-y-2">
            {domainPolicies.slice(0, 5).map((policy, idx) => (
              <div key={idx} className="flex items-center justify-between p-2 bg-gray-50 rounded">
                <div>
                  <span className="font-mono text-sm">{policy.pattern}</span>
                  <span className="ml-2 text-xs text-gray-500">→ {policy.fetcher}</span>
                </div>
                <span className="text-xs text-gray-400">Priority: {policy.priority}</span>
              </div>
            ))}
          </div>
        ) : (
          <div className="text-gray-500">No custom policies configured</div>
        )}
      </div>

      {/* Live Logs */}
      <div className="bg-white p-6 rounded-lg shadow">
        <h2 className="text-xl font-semibold mb-4">Execution Logs</h2>
        <div className="bg-gray-900 text-gray-100 p-4 rounded h-64 overflow-y-auto">
          {logs.length === 0 ? (
            <div className="text-gray-500">No logs yet. Start crawl to see logs.</div>
          ) : (
            logs.map((log, index) => <LogLine key={index} log={log} />)
          )}
        </div>
      </div>
    </div>
  );
}