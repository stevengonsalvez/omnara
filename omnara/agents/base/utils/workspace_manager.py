#!/usr/bin/env python3
# ABOUTME: Workspace management utilities for agent containers
# Handles file operations, git operations, and workspace isolation

import os
import shutil
import subprocess
from pathlib import Path
from typing import Optional, List, Dict, Any
from contextlib import contextmanager

class WorkspaceManager:
    """Manages the agent's workspace within the container."""
    
    def __init__(self, workspace_path: Optional[str] = None):
        """Initialize workspace manager.
        
        Args:
            workspace_path: Path to workspace directory (defaults to OMNARA_WORKSPACE env var)
        """
        self.workspace_path = Path(
            workspace_path or os.environ.get("OMNARA_WORKSPACE", "/workspace")
        )
        self.ensure_workspace_exists()
    
    def ensure_workspace_exists(self):
        """Ensure the workspace directory exists and is accessible."""
        self.workspace_path.mkdir(parents=True, exist_ok=True)
        
        # Check permissions
        if not os.access(self.workspace_path, os.R_OK | os.W_OK):
            raise PermissionError(f"Workspace {self.workspace_path} is not readable/writable")
    
    @contextmanager
    def temporary_directory(self, prefix: str = "tmp_"):
        """Create a temporary directory within the workspace.
        
        Args:
            prefix: Prefix for the temporary directory name
            
        Yields:
            Path to the temporary directory
        """
        import tempfile
        temp_dir = Path(tempfile.mkdtemp(prefix=prefix, dir=self.workspace_path))
        try:
            yield temp_dir
        finally:
            if temp_dir.exists():
                shutil.rmtree(temp_dir)
    
    def list_files(self, pattern: str = "*", recursive: bool = False) -> List[Path]:
        """List files in the workspace matching a pattern.
        
        Args:
            pattern: Glob pattern for file matching
            recursive: Whether to search recursively
            
        Returns:
            List of matching file paths
        """
        if recursive:
            return list(self.workspace_path.rglob(pattern))
        return list(self.workspace_path.glob(pattern))
    
    def read_file(self, file_path: str) -> str:
        """Read a file from the workspace.
        
        Args:
            file_path: Relative path to the file within workspace
            
        Returns:
            File contents as string
        """
        full_path = self.workspace_path / file_path
        if not full_path.exists():
            raise FileNotFoundError(f"File {file_path} not found in workspace")
        
        with open(full_path, 'r', encoding='utf-8') as f:
            return f.read()
    
    def write_file(self, file_path: str, content: str, create_dirs: bool = True):
        """Write content to a file in the workspace.
        
        Args:
            file_path: Relative path to the file within workspace
            content: Content to write
            create_dirs: Whether to create parent directories if they don't exist
        """
        full_path = self.workspace_path / file_path
        
        if create_dirs:
            full_path.parent.mkdir(parents=True, exist_ok=True)
        
        with open(full_path, 'w', encoding='utf-8') as f:
            f.write(content)
    
    def run_command(self, command: List[str], **kwargs) -> subprocess.CompletedProcess:
        """Run a command within the workspace directory.
        
        Args:
            command: Command and arguments as list
            **kwargs: Additional arguments for subprocess.run
            
        Returns:
            CompletedProcess instance
        """
        return subprocess.run(
            command,
            cwd=self.workspace_path,
            capture_output=True,
            text=True,
            **kwargs
        )
    
    def git_status(self) -> Dict[str, Any]:
        """Get git status of the workspace.
        
        Returns:
            Dictionary with git status information
        """
        try:
            # Check if workspace is a git repository
            result = self.run_command(["git", "rev-parse", "--is-inside-work-tree"])
            if result.returncode != 0:
                return {"is_git_repo": False}
            
            # Get current branch
            branch_result = self.run_command(["git", "branch", "--show-current"])
            current_branch = branch_result.stdout.strip()
            
            # Get status
            status_result = self.run_command(["git", "status", "--porcelain"])
            has_changes = bool(status_result.stdout.strip())
            
            # Get last commit
            commit_result = self.run_command(["git", "log", "-1", "--oneline"])
            last_commit = commit_result.stdout.strip()
            
            return {
                "is_git_repo": True,
                "current_branch": current_branch,
                "has_changes": has_changes,
                "last_commit": last_commit,
                "status_output": status_result.stdout
            }
        except Exception as e:
            return {"is_git_repo": False, "error": str(e)}
    
    def git_diff(self) -> Optional[str]:
        """Get git diff of the workspace.
        
        Returns:
            Git diff output or None if not a git repo
        """
        try:
            result = self.run_command(["git", "diff", "HEAD"])
            if result.returncode == 0:
                return result.stdout
            return None
        except Exception:
            return None
    
    def cleanup_workspace(self, exclude_patterns: List[str] = None):
        """Clean up the workspace, removing temporary files.
        
        Args:
            exclude_patterns: List of patterns to exclude from cleanup
        """
        exclude_patterns = exclude_patterns or [".git", ".env", "*.log"]
        
        # Default cleanup patterns
        cleanup_patterns = ["*.tmp", "*.pyc", "__pycache__", ".pytest_cache"]
        
        for pattern in cleanup_patterns:
            for file_path in self.workspace_path.rglob(pattern):
                # Check if file should be excluded
                should_exclude = any(
                    file_path.match(exc_pattern) for exc_pattern in exclude_patterns
                )
                
                if not should_exclude:
                    if file_path.is_dir():
                        shutil.rmtree(file_path)
                    else:
                        file_path.unlink()