import React, { useState, useEffect } from 'react';
import { PlayIcon, DownloadIcon, PlusIcon, TrashIcon } from '@radix-ui/react-icons';
import axios from 'axios';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8100';

interface Phase3Config {
  llm: {
    provider: 'openai' | 'anthropic' | 'google';
    api_key: string;
    model: string;
    temperature: number;
  };
  chunking: {
    chunk_size: number;
  };
  concurrency: number;
  deduplication: {
    enabled: boolean;
    simhash_threshold: number;
  };
  output: {
    formats: string[];
    generate_pivots: boolean;
  };
}

interface ExtractionJob {
  name: string;
  enabled: boolean;
  scope: string;
  prompt: string;
  tag_groups: string[];
}

interface LogEntry {
  timestamp: string;
  level: string;
  message: string;
}

export default function Phase3Tab() {
  const [config, setConfig] = useState<Phase3Config>({
    llm: {
      provider: 'openai',
      api_key: '',
      model: 'gpt-4o-mini',
      temperature: 0.2
    },
    chunking: {
      chunk_size: 600
    },
    concurrency: 20,
    deduplication: {
      enabled: true,
      simhash_threshold: 3
    },
    output: {
      formats: ['jsonl', 'csv'],
      generate_pivots: true
    }
  });

  const [jobs, setJobs] = useState<ExtractionJob[]>([]);
  const [isRunning, setIsRunning] = useState(false);
  const [currentRunId, setCurrentRunId] = useState<string | null>(null);
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const [results, setResults] = useState<any>(null);
  const [socket, setSocket] = useState<WebSocket | null>(null);
  const [selectedJob, setSelectedJob] = useState<string | null>(null);

  // Load jobs on mount
  useEffect(() => {
    loadJobs();
  }, []);

  const loadJobs = async () => {
    try {
      const response = await axios.get(`${API_URL}/api/jobs`);
      setJobs(response.data);
    } catch (error) {
      console.error('Failed to load jobs:', error);
    }
  };

  // Start Phase 3 run
  const startPhase3 = async () => {
    try {
      setIsRunning(true);
      setLogs([]);
      setResults(null);

      const response = await axios.post(`${API_URL}/api/runs/phase3`, config);
      
      const { run_id } = response.data;
      setCurrentRunId(run_id);
      
      // Connect to WebSocket for logs
      connectToLogs(run_id);
      
      // Poll for results
      pollResults(run_id);
    } catch (error: any) {
      console.error('Failed to start Phase 3:', error);
      alert(error.response?.data?.error || 'Failed to start Phase 3');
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
        const response = await axios.get(`${API_URL}/api/runs/${runId}/phase3/results`);
        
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

  // Download results
  const downloadResults = async (jobName: string, format: string) => {
    if (!currentRunId) return;
    
    try {
      const response = await axios.get(
        `${API_URL}/api/runs/${currentRunId}/phase3/extractions/${jobName}?format=${format}`,
        { responseType: format === 'csv' ? 'blob' : 'json' }
      );
      
      if (format === 'csv') {
        const blob = new Blob([response.data], { type: 'text/csv' });
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `${jobName}_extracted.csv`;
        a.click();
        window.URL.revokeObjectURL(url);
      } else {
        const blob = new Blob([JSON.stringify(response.data.records, null, 2)], { type: 'application/json' });
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `${jobName}_extracted.json`;
        a.click();
        window.URL.revokeObjectURL(url);
      }
    } catch (error) {
      console.error('Failed to download results:', error);
    }
  };

  // Download pivot table
  const downloadPivot = async (tagGroup: string) => {
    if (!currentRunId) return;
    
    try {
      const response = await axios.get(
        `${API_URL}/api/runs/${currentRunId}/phase3/pivots/${tagGroup}`,
        { responseType: 'blob' }
      );
      
      const blob = new Blob([response.data], { type: 'text/csv' });
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${tagGroup}_pivot.csv`;
      a.click();
      window.URL.revokeObjectURL(url);
    } catch (error) {
      console.error('Failed to download pivot:', error);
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
        <h2 className="text-xl font-semibold mb-4">Extraction Configuration</h2>
        
        {/* LLM Settings */}
        <div className="mb-6">
          <h3 className="font-medium mb-3">LLM Settings</h3>
          <div className="grid grid-cols-3 gap-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                Provider
              </label>
              <select
                value={config.llm.provider}
                onChange={(e) => setConfig({
                  ...config,
                  llm: { ...config.llm, provider: e.target.value as any }
                })}
                className="w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500"
                disabled={isRunning}
              >
                <option value="openai">OpenAI</option>
                <option value="anthropic">Anthropic</option>
                <option value="google">Google</option>
              </select>
            </div>
            
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                API Key
              </label>
              <input
                type="password"
                value={config.llm.api_key}
                onChange={(e) => setConfig({
                  ...config,
                  llm: { ...config.llm, api_key: e.target.value }
                })}
                className="w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500"
                placeholder={config.llm.provider === 'openai' ? 'sk-...' : 'API key'}
                disabled={isRunning}
              />
            </div>
            
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                Model
              </label>
              <input
                type="text"
                value={config.llm.model}
                onChange={(e) => setConfig({
                  ...config,
                  llm: { ...config.llm, model: e.target.value }
                })}
                className="w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500"
                disabled={isRunning}
              />
            </div>
          </div>
        </div>

        {/* Processing Settings */}
        <div className="grid grid-cols-3 gap-4 mb-6">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Chunk Size (tokens)
            </label>
            <input
              type="number"
              value={config.chunking.chunk_size}
              onChange={(e) => setConfig({
                ...config,
                chunking: { chunk_size: parseInt(e.target.value) }
              })}
              className="w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500"
              min="100"
              max="2000"
              disabled={isRunning}
            />
          </div>
          
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Concurrency
            </label>
            <input
              type="number"
              value={config.concurrency}
              onChange={(e) => setConfig({
                ...config,
                concurrency: parseInt(e.target.value)
              })}
              className="w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500"
              min="1"
              max="50"
              disabled={isRunning}
            />
          </div>
          
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Temperature
            </label>
            <input
              type="number"
              value={config.llm.temperature}
              onChange={(e) => setConfig({
                ...config,
                llm: { ...config.llm, temperature: parseFloat(e.target.value) }
              })}
              className="w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500"
              min="0"
              max="2"
              step="0.1"
              disabled={isRunning}
            />
          </div>
        </div>

        {/* Deduplication Settings */}
        <div className="mb-6 p-4 bg-gray-50 rounded">
          <label className="flex items-center mb-2">
            <input
              type="checkbox"
              checked={config.deduplication.enabled}
              onChange={(e) => setConfig({
                ...config,
                deduplication: {
                  ...config.deduplication,
                  enabled: e.target.checked
                }
              })}
              className="mr-2"
              disabled={isRunning}
            />
            <span className="font-medium">Enable Deduplication</span>
          </label>
          
          {config.deduplication.enabled && (
            <div className="ml-6">
              <label className="block text-sm text-gray-600 mb-1">
                SimHash Threshold
              </label>
              <input
                type="number"
                value={config.deduplication.simhash_threshold}
                onChange={(e) => setConfig({
                  ...config,
                  deduplication: {
                    ...config.deduplication,
                    simhash_threshold: parseInt(e.target.value)
                  }
                })}
                className="w-32 px-2 py-1 border border-gray-300 rounded"
                min="0"
                max="10"
                disabled={isRunning}
              />
              <span className="ml-2 text-sm text-gray-500">
                (Lower = stricter matching)
              </span>
            </div>
          )}
        </div>

        {/* Action Buttons */}
        <div className="flex gap-4">
          <button
            onClick={startPhase3}
            disabled={isRunning || !config.llm.api_key}
            className={`flex items-center gap-2 px-4 py-2 rounded font-medium transition-colors ${
              isRunning || !config.llm.api_key
                ? 'bg-gray-300 text-gray-500 cursor-not-allowed' 
                : 'bg-blue-500 text-white hover:bg-blue-600'
            }`}
          >
            <PlayIcon />
            {isRunning ? 'Extracting...' : 'Start Extraction'}
          </button>
        </div>
      </div>

      {/* Extraction Jobs */}
      <div className="bg-white p-6 rounded-lg shadow">
        <div className="flex justify-between items-center mb-4">
          <h2 className="text-xl font-semibold">Extraction Jobs</h2>
          <button className="text-blue-600 hover:text-blue-800">
            <PlusIcon className="inline mr-1" /> Add Job
          </button>
        </div>
        
        {jobs.length > 0 ? (
          <div className="space-y-2">
            {jobs.map((job) => (
              <div
                key={job.name}
                className="flex items-center justify-between p-3 border rounded hover:bg-gray-50"
              >
                <div className="flex items-center gap-3">
                  <input
                    type="checkbox"
                    checked={job.enabled}
                    readOnly
                    className="rounded"
                  />
                  <div>
                    <div className="font-medium">{job.name}</div>
                    <div className="text-sm text-gray-500">
                      {job.scope} | {job.prompt} | Tags: {job.tag_groups.join(', ')}
                    </div>
                  </div>
                </div>
                <button
                  onClick={() => setSelectedJob(job.name)}
                  className="text-sm text-blue-600 hover:text-blue-800"
                >
                  Configure
                </button>
              </div>
            ))}
          </div>
        ) : (
          <div className="text-gray-500 text-center py-8">
            No extraction jobs configured
          </div>
        )}
      </div>

      {/* Results Summary */}
      {results && (
        <div className="bg-white p-6 rounded-lg shadow">
          <h2 className="text-xl font-semibold mb-4">Extraction Results</h2>
          
          {/* Metrics */}
          <div className="grid grid-cols-4 gap-4 mb-6">
            <div className="bg-gray-50 p-4 rounded">
              <div className="text-2xl font-bold text-blue-600">
                {results.metrics?.total_bundles || 0}
              </div>
              <div className="text-sm text-gray-600">Bundles Processed</div>
            </div>
            <div className="bg-gray-50 p-4 rounded">
              <div className="text-2xl font-bold text-green-600">
                {results.metrics?.total_extracted || 0}
              </div>
              <div className="text-sm text-gray-600">Records Extracted</div>
            </div>
            <div className="bg-gray-50 p-4 rounded">
              <div className="text-2xl font-bold text-purple-600">
                {Object.keys(results.output_files || {}).length}
              </div>
              <div className="text-sm text-gray-600">Output Files</div>
            </div>
            <div className="bg-gray-50 p-4 rounded">
              <div className="text-2xl font-bold text-orange-600">
                ${results.metrics?.total_cost || '0.00'}
              </div>
              <div className="text-sm text-gray-600">Total Cost</div>
            </div>
          </div>

          {/* Output Files */}
          {results.output_files && Object.keys(results.output_files).length > 0 && (
            <div className="mb-6">
              <h3 className="font-semibold mb-3">Extracted Data</h3>
              <div className="space-y-2">
                {Object.entries(results.output_files).map(([jobName, info]: [string, any]) => (
                  <div key={jobName} className="flex items-center justify-between p-3 bg-gray-50 rounded">
                    <div>
                      <span className="font-medium">{jobName}</span>
                      <span className="ml-2 text-sm text-gray-500">
                        ({info.records} records, {info.size_kb} KB)
                      </span>
                    </div>
                    <div className="flex gap-2">
                      <button
                        onClick={() => downloadResults(jobName, 'json')}
                        className="text-sm px-3 py-1 bg-blue-500 text-white rounded hover:bg-blue-600"
                      >
                        JSON
                      </button>
                      <button
                        onClick={() => downloadResults(jobName, 'csv')}
                        className="text-sm px-3 py-1 bg-green-500 text-white rounded hover:bg-green-600"
                      >
                        CSV
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Pivot Tables */}
          {results.pivot_tables && results.pivot_tables.length > 0 && (
            <div>
              <h3 className="font-semibold mb-3">Pivot Tables</h3>
              <div className="flex gap-3">
                {results.pivot_tables.map((pivot: string) => {
                  const tagGroup = pivot.replace('_pivot.csv', '');
                  return (
                    <button
                      key={pivot}
                      onClick={() => downloadPivot(tagGroup)}
                      className="flex items-center gap-2 px-4 py-2 bg-purple-500 text-white rounded hover:bg-purple-600"
                    >
                      <DownloadIcon />
                      {tagGroup} Pivot
                    </button>
                  );
                })}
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
            <div className="text-gray-500">No logs yet. Start extraction to see logs.</div>
          ) : (
            logs.map((log, index) => <LogLine key={index} log={log} />)
          )}
        </div>
      </div>
    </div>
  );
}