import sys
import os
import time
import datetime
import subprocess
import numpy as np
import pygame
from pygame.locals import *
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
import logging

# Paths to the directories containing videos
video_dir_main = "/home/vcs/Desktop/main"
video_dir_schedule = "/home/vcs/Desktop/timescheduling"

# Global sets to store video files
video_files_main = set()
video_files_schedule = {}

# Configure logging
log_file = "/home/vcs/Desktop/video_player_log.txt"

# Delete the previous log file and create a new one
if os.path.exists(log_file):
    os.remove(log_file)

# Set up logging
logging.basicConfig(
    filename=log_file,
    level=logging.DEBUG,
    format='%(asctime)s - %(levelname)s - %(message)s',
)

# Function to update the list of video files in the main directory
def update_video_files_main():
    global video_files_main
    current_files = set(f for f in os.listdir(video_dir_main) if os.path.isfile(os.path.join(video_dir_main, f)))
    video_files_main = current_files
    logging.info(f"Main folder updated: {video_files_main}")

# Function to update the list of video files in the schedule directory
def update_video_files_schedule():
    global video_files_schedule
    current_files = {}
    for f in os.listdir(video_dir_schedule):
        if os.path.isfile(os.path.join(video_dir_schedule, f)):
            try:
                name, ext = os.path.splitext(f)
                yy, mm, dd, hr, min, duration = name.split('_')
                year = int(yy) + 2000  # Correctly interpret the year
                start_time = datetime.datetime(year, int(mm), int(dd), int(hr), int(min))
                duration = int(duration[2:])  # Remove 'pl' and convert to int
                end_time = start_time + datetime.timedelta(minutes=duration)
                if start_time not in current_files:
                    current_files[start_time] = []
                current_files[start_time].append((f, end_time))
                logging.info(f"Scheduled video found: {f}, start_time: {start_time}, end_time: {end_time}")
            except ValueError:
                logging.error(f"Skipping invalid file: {f}")
                continue  # Skip files that do not match the expected format
    video_files_schedule = current_files

# Initial update of video files
update_video_files_main()
update_video_files_schedule()

# Event handler for directory changes
class VideoDirHandler(FileSystemEventHandler):
    def on_modified(self, event):
        if event.src_path.startswith(video_dir_main):
            update_video_files_main()
        elif event.src_path.startswith(video_dir_schedule):
            update_video_files_schedule()

    def on_created(self, event):
        if event.src_path.startswith(video_dir_main):
            update_video_files_main()
        elif event.src_path.startswith(video_dir_schedule):
            update_video_files_schedule()

    def on_deleted(self, event):
        if event.src_path.startswith(video_dir_main):
            update_video_files_main()
        elif event.src_path.startswith(video_dir_schedule):
            update_video_files_schedule()

# Function to play a video using ffmpeg and pygame for full screen
def play_video(video_path, screen, screen_width, screen_height):
    try:
        logging.info(f"Playing video: {video_path}")

        # Start ffmpeg process to decode the video
        command = [
            'ffmpeg', 
            '-i', video_path, 
            '-f', 'rawvideo', 
            '-pix_fmt', 'rgb24', 
            '-s', f'{screen_width}x{screen_height}', 
            '-an', 
            '-sn', 
            '-']
        
        process = subprocess.Popen(command, stdout=subprocess.PIPE, bufsize=10**8)

        clock = pygame.time.Clock()

        while True:
            # Read a raw frame from ffmpeg
            raw_frame = process.stdout.read(screen_width * screen_height * 3)
            if len(raw_frame) != screen_width * screen_height * 3:
                break

            # Convert raw frame data to a numpy array and then to a pygame surface
            frame = np.frombuffer(raw_frame, np.uint8).reshape((screen_height, screen_width, 3))
            frame_surface = pygame.surfarray.make_surface(frame.swapaxes(0, 1))

            # Display the frame on the screen
            screen.blit(frame_surface, (0, 0))
            pygame.display.flip()

            # Handle pygame events
            for event in pygame.event.get():
                if event.type == QUIT or (event.type == KEYDOWN and event.key == K_q):
                    pygame.quit()
                    process.terminate()
                    return

            clock.tick(30)  # Assuming video is 30fps, adjust as needed

        process.stdout.close()
        process.wait()
        logging.info(f"Finished playing: {video_path}")

    except Exception as e:
        logging.error(f"Error playing video: {e}")

# Set up the watchdog observer
event_handler = VideoDirHandler()
observer = Observer()
observer.schedule(event_handler, video_dir_main, recursive=False)
observer.schedule(event_handler, video_dir_schedule, recursive=False)
observer.start()

# Initialize pygame
pygame.init()

# Get the screen resolution
screen_resolution = pygame.display.Info()
screen_width, screen_height = screen_resolution.current_w, screen_resolution.current_h

# Set up the full-screen display
screen = pygame.display.set_mode((screen_width, screen_height), pygame.FULLSCREEN)

# Add a variable to keep track of the last played video in the main folder
last_played_main_index = -1

# Function to remove past scheduled videos
def remove_past_scheduled_videos():
    global video_files_schedule
    current_time = datetime.datetime.now()

    # Collect videos that are past their end time
    videos_to_remove = []
    for start_time, videos in video_files_schedule.items():
        for video_file, end_time in videos:
            if current_time > end_time:
                video_path = os.path.join(video_dir_schedule, video_file)
                if os.path.exists(video_path):
                    os.remove(video_path)
                    logging.info(f"Deleted past video: {video_file}")
                videos_to_remove.append((start_time, video_file))

    # Remove the deleted videos from the schedule
    for start_time, video_file in videos_to_remove:
        video_files_schedule[start_time] = [
            (vf, et) for vf, et in video_files_schedule[start_time] if vf != video_file
        ]
        if not video_files_schedule[start_time]:
            del video_files_schedule[start_time]  # Remove empty slots

# Main loop
try:
    while True:
        current_time = datetime.datetime.now()
        video_played = False
        logging.info(f"Current time: {current_time}")

        # Check and remove past scheduled videos
        remove_past_scheduled_videos()

        # Check scheduled videos
        for start_time in sorted(video_files_schedule.keys()):
            if start_time <= current_time:
                videos_to_play = video_files_schedule[start_time]
                for video_file, end_time in videos_to_play:
                    if current_time < end_time:
                        video_path = os.path.join(video_dir_schedule, video_file)
                        if os.path.exists(video_path):
                            # Stop previous video before playing the next one
                            pygame.display.quit()  # This will stop the display surface
                            time.sleep(0.5)  # Wait a bit before starting the next video
                            play_video(video_path, screen, screen_width, screen_height)
                            video_played = True
                            break

        # If no scheduled video is playing, play from the main folder
        if not video_played and video_files_main:
            # Increment index to play the next video
            last_played_main_index = (last_played_main_index + 1) % len(video_files_main)
            video_file = sorted(video_files_main)[last_played_main_index]
            video_path = os.path.join(video_dir_main, video_file)
            if os.path.exists(video_path):
                play_video(video_path, screen, screen_width, screen_height)

        # Fill the screen with black while waiting for the next video
        if not video_played:
            screen.fill((0, 0, 0))
            pygame.display.flip()

        # Wait for a short period before checking again
        time.sleep(0.5)  # Reduced sleep time for faster response
finally:
    # Stop observer when done
    observer.stop()
    observer.join()

    # Quit pygame when done
    pygame.quit()
    logging.info("Program terminated.")
