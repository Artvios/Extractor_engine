import React, { useState, useEffect } from 'react';
import { ReloadIcon, PlayIcon, DownloadIcon } from '@radix-ui/react-icons';
import axios from 'axios';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8100';

interface Phase1Config {
  seeds_file: string;
  llm_config: {
    api_key: string;
    model: string;
    max_concurrency: number;
    temperature: number;
  };
  search_config: {
    max_concurrent: number;
    results_per_query: number;
    engines: string[];
  };
  ranking_config: {
    min_score: number;
    max_results: number;
  };
}

interface LogEntry {
  timestamp: string;
  level: string;
  message: string;
}

interface RankedURL {
  url: string;
  title: string;
  score: number;
  tags: string[];
}

export default function Phase1Tab() {
  const [config, setConfig] = useState<Phase1Config>({
    seeds_file: 'seeds/default.txt',
    llm_config: {
      api_key: '',
      model: 'gpt-3.5-turbo',
      max_concurrency: 5,
      temperature: 0.7
    },
    search_config: {
      max_concurrent: 10,
      results_per_query: 50,
      engines: ['google', 'bing', 'duckduckgo']
    },
    ranking_config: {
      min_score: 0.3,
      max_results: 100
    }
  });
  
  const [isRunning, setIsRunning] = useState(false);
  const [currentRunId, setCurrentRunId] = useState<string | null>(null);
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const [results, setResults] = useState<any>(null);
  const [socket, setSocket] = useState<WebSocket | null>(null);
  const [seeds, setSeeds] = useState("quant interview question\nquantitative finance interview\n量化面试题");

  // Start Phase 1 run
  const startPhase1 = async () => {
    try {
      setIsRunning(true);
      setLogs([]);
      setResults(null);
      
      // Create temporary seeds file content
      const seedsData = seeds.split('\n').filter(s => s.trim());
      
      // Start the run
      const response = await axios.post(`${API_URL}/api/runs/phase1`, {
        ...config,
        seeds_data: seedsData // We'd need to handle this on backend
      });
      
      const { run_id } = response.data;
      setCurrentRunId(run_id);
      
      // Connect to WebSocket for logs
      connectToLogs(run_id);
      
      // Poll for results
      pollResults(run_id);
    } catch (error) {
      console.error('Failed to start Phase 1:', error);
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
        const response = await axios.get(`${API_URL}/api/runs/${runId}/phase1/results`);
        
        if (response.data.status === 'completed') {
          setResults(response.data);
          setIsRunning(false);
          if (socket) socket.close();
        } else if (response.data.status === 'failed') {
          setIsRunning(false);
          if (socket) socket.close();
        } else {
          // Still running, check again in 2 seconds
          setTimeout(checkStatus, 2000);
        }
      } catch (error) {
        console.error('Failed to check status:', error);
        setTimeout(checkStatus, 2000);
      }
    };
    
    checkStatus();
  };

  // Download results
  const downloadResults = async () => {
    if (!currentRunId) return;
    
    try {
      const response = await axios.get(`${API_URL}/api/runs/${currentRunId}/phase1/urls`);
      const urls = response.data.join('\n');
      
      const blob = new Blob([urls], { type: 'text/plain' });
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `phase1_urls_${currentRunId}.txt`;
      a.click();
      window.URL.revokeObjectURL(url);
    } catch (error) {
      console.error('Failed to download results:', error);
    }
  };

  // Cleanup WebSocket on unmount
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
        <h2 className="text-xl font-semibold mb-4">Configuration</h2>
        
        {/* Seeds Input */}
        <div className="mb-4">
          <label className="block text-sm font-medium text-gray-700 mb-2">
            Seed Phrases (one per line)
          </label>
          <textarea
            value={seeds}
            onChange={(e) => setSeeds(e.target.value)}
            className="w-full h-32 px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500"
            placeholder="Enter seed phrases..."
            disabled={isRunning}
          />
        </div>

        {/* LLM Config */}
        <div className="grid grid-cols-2 gap-4 mb-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              OpenAI API Key
            </label>
            <input
              type="password"
              value={config.llm_config.api_key}
              onChange={(e) => setConfig({
                ...config,
                llm_config: { ...config.llm_config, api_key: e.target.value }
              })}
              className="w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500"
              placeholder="sk-..."
              disabled={isRunning}
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Model
            </label>
            <select
              value={config.llm_config.model}
              onChange={(e) => setConfig({
                ...config,
                llm_config: { ...config.llm_config, model: e.target.value }
              })}
              className="w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500"
              disabled={isRunning}
            >
              <option value="gpt-3.5-turbo">GPT-3.5 Turbo</option>
              <option value="gpt-4">GPT-4</option>
              <option value="gpt-4-turbo-preview">GPT-4 Turbo</option>
            </select>
          </div>
        </div>

        {/* Search Config */}
        <div className="grid grid-cols-2 gap-4 mb-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Results per Query
            </label>
            <input
              type="number"
              value={config.search_config.results_per_query}
              onChange={(e) => setConfig({
                ...config,
                search_config: { ...config.search_config, results_per_query: parseInt(e.target.value) }
              })}
              className="w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500"
              min="10"
              max="100"
              disabled={isRunning}
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Max Results
            </label>
            <input
              type="number"
              value={config.ranking_config.max_results}
              onChange={(e) => setConfig({
                ...config,
                ranking_config: { ...config.ranking_config, max_results: parseInt(e.target.value) }
              })}
              className="w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500"
              min="10"
              max="500"
              disabled={isRunning}
            />
          </div>
        </div>

        {/* Action Buttons */}
        <div className="flex gap-4">
          <button
            onClick={startPhase1}
            disabled={isRunning || !config.llm_config.api_key}
            className={`flex items-center gap-2 px-4 py-2 rounded font-medium transition-colors ${
              isRunning || !config.llm_config.api_key
                ? 'bg-gray-300 text-gray-500 cursor-not-allowed' 
                : 'bg-blue-500 text-white hover:bg-blue-600'
            }`}
          >
            <PlayIcon />
            {isRunning ? 'Running...' : 'Start Discovery'}
          </button>
          
          {results && (
            <button
              onClick={downloadResults}
              className="flex items-center gap-2 px-4 py-2 rounded font-medium bg-green-500 text-white hover:bg-green-600 transition-colors"
            >
              <DownloadIcon />
              Download URLs
            </button>
          )}
        </div>
      </div>

      {/* Results Summary */}
      {results && (
        <div className="bg-white p-6 rounded-lg shadow">
          <h2 className="text-xl font-semibold mb-4">Results Summary</h2>
          <div className="grid grid-cols-3 gap-4 mb-4">
            <div className="bg-gray-50 p-4 rounded">
              <div className="text-2xl font-bold text-blue-600">
                {results.metrics?.seed_count || 0}
              </div>
              <div className="text-sm text-gray-600">Seeds Processed</div>
            </div>
            <div className="bg-gray-50 p-4 rounded">
              <div className="text-2xl font-bold text-green-600">
                {results.metrics?.total_queries || 0}
              </div>
              <div className="text-sm text-gray-600">Search Queries</div>
            </div>
            <div className="bg-gray-50 p-4 rounded">
              <div className="text-2xl font-bold text-purple-600">
                {results.metrics?.total_urls || 0}
              </div>
              <div className="text-sm text-gray-600">URLs Discovered</div>
            </div>
          </div>

          {/* Top URLs */}
          {results.ranked_urls && (
            <div>
              <h3 className="font-semibold mb-2">Top Ranked URLs</h3>
              <div className="space-y-2 max-h-64 overflow-y-auto">
                {results.ranked_urls.map((url: RankedURL, idx: number) => (
                  <div key={idx} className="border rounded p-3">
                    <div className="flex justify-between items-start">
                      <div className="flex-1">
                        <a 
                          href={url.url} 
                          target="_blank" 
                          rel="noopener noreferrer"
                          className="text-blue-600 hover:underline font-medium"
                        >
                          {url.title || url.url}
                        </a>
                        <div className="text-sm text-gray-500 mt-1">
                          Score: {url.score.toFixed(3)}
                          {url.tags.length > 0 && (
                            <span className="ml-2">
                              Tags: {url.tags.join(', ')}
                            </span>
                          )}
                        </div>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Live Logs */}
      <div className="bg-white p-6 rounded-lg shadow">
        <h2 className="text-xl font-semibold mb-4">Execution Logs</h2>
        <div className="bg-gray-900 text-gray-100 p-4 rounded h-64 overflow-y-auto">
          {logs.length === 0 ? (
            <div className="text-gray-500">No logs yet. Start discovery to see logs.</div>
          ) : (
            logs.map((log, index) => <LogLine key={index} log={log} />)
          )}
        </div>
      </div>
    </div>
  );
}