"""
Centralized logging configuration for the application
"""
import logging
import os
from datetime import datetime
from logging.handlers import RotatingFileHandler

def setup_logging(app_name='medical_regulatory_kb', log_level=logging.INFO):
    """
    Setup logging with both file and console handlers
    
    Args:
        app_name: Name of the application (used for log file naming)
        log_level: Logging level (default: INFO)
    """
    # Create logs directory if it doesn't exist
    logs_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'logs')
    os.makedirs(logs_dir, exist_ok=True)
    
    # Create log filename with date
    log_filename = os.path.join(logs_dir, f'{app_name}_{datetime.now().strftime("%Y%m%d")}.log')
    
    # Create root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)
    
    # Remove existing handlers
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)
    
    # Create formatters
    detailed_formatter = logging.Formatter(
        '[%(asctime)s] %(levelname)s [%(name)s:%(funcName)s:%(lineno)d] - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    
    console_formatter = logging.Formatter(
        '[%(asctime)s] %(levelname)s - %(message)s',
        datefmt='%H:%M:%S'
    )
    
    # File handler with rotation (max 10MB, keep 5 backups)
    file_handler = RotatingFileHandler(
        log_filename,
        maxBytes=10*1024*1024,  # 10MB
        backupCount=5,
        encoding='utf-8'
    )
    file_handler.setLevel(log_level)
    file_handler.setFormatter(detailed_formatter)
    
    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.WARNING)
    console_handler.setFormatter(console_formatter)
    
    # Add handlers to root logger
    root_logger.addHandler(file_handler)
    root_logger.addHandler(console_handler)
    
    # Log startup message
    root_logger.info("="*80)
    root_logger.info(f"Logging initialized for {app_name}")
    root_logger.info(f"Log file: {log_filename}")
    root_logger.info(f"Log level: {logging.getLevelName(log_level)}")
    root_logger.info("="*80)
    
    return root_logger