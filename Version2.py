import tkinter as tk
from datetime import datetime
import requests
import threading
import queue
import board
import adafruit_bme280.basic as adafruit_bme280


#Sensor setup
sensor_address = 0x76 #Find address for the i2c sensor
sensor_refresh = 5000
sensor_offset = 0.0

#Weather refresh
weather_refresh = 60000
retry_ms = 60000


class Weather:
    

    def __init__(self, app):

        #Easier to change the BG color from here
        self.background_color = "#101820"
                
        self.drizzle_color = "#476AB0"
        self.clouds_color = "#404d67"
        self.rain_color = "#203867"

        self.app = app
        app.title("Weather Display")
        app.geometry("1024x600")
        app.configure(bg=self.background_color)
        app.attributes("-fullscreen", False)

        

        #Making the grid for the panels
        for col in range(4):
            self.app.columnconfigure(col, weight=1, uniform="panel")
            self.app.rowconfigure(1, weight=1)

        #Top display for the date and time
        heading = tk.Label(self.app, font=("Helvetica", 24), bg=self.background_color, fg="white")
        heading.grid(row=0, column=0, columnspan=4, pady=(12, 0))

        #Making the panels for the data
        self.inside_value, _ = self.configPanel(0, "INSIDE")
        self.outside_value, outside_frame = self.configPanel(1, "OUTSIDE")
        self.forecast_value, _ = self.configPanel(2, "TODAY", big=False)
        self.description_label, _ = self.configPanel(3, "CONDITIONS", big=False)
        self.feels_like = tk.Label(outside_frame, text="Feels Like: --", font=("Helvetica", 22), bg=self.background_color, fg="white")
        self.feels_like.pack(pady=(0, 20))


        #Hourly strip at the bottom
        tk.Frame(self.app, height=2, bg="white").grid(
            row=2, column=0, columnspan=4, sticky="ew", padx=20)
        hourly_frame = tk.Frame(self.app, bg=self.background_color)
        hourly_frame.grid(
            row=3, column=0, columnspan=4, sticky="ew", padx=20, pady=(6, 4))
        self.hour_labels = []
        for column in range(8):
            hourly_frame.columnconfigure(column, weight=1, uniform="hour")
            time_label = tk.Label(
                hourly_frame, text="--", font=("Helvetica", 15),
                bg=self.background_color, fg="white")
            time_label.grid(row=0, column=column)
            temperature_label = tk.Label(
                hourly_frame, text="--", font=("Helvetica", 26, "bold"),
                bg=self.background_color, fg="white")
            temperature_label.grid(row=1, column=column)
            self.hour_labels.append((time_label, temperature_label))

        #Starting loops
        self.sensor = self.setup_sensor()
        self.update_inside()
        self.start_weather_fetch()
        self.get_weather()
        self.head_update(heading)
        
        

    def configPanel(self, column, title, big=True):
        frame = tk.Frame(self.app, bg=self.background_color)
        frame.grid(row=1, column=column, sticky="nsew", padx=10, pady=10)

        tk.Label(frame, text=title, font=("Helvetica", 22, "bold"), bg=self.background_color, fg= "#4fc3f7").pack(pady=(30, 10))

        font = ("Helvetica", 64, "bold") if big else ("Helvetica", 22)
        value = tk.Label(frame, text="--", font=font, bg=self.background_color, fg= "white", justify="center")
        value.pack(expand=True)
        if big:
            value.pack(pady=(30,5))
        else:
            value.pack(expand=True)
        return value, frame

    def setup_sensor(self):
        try:
            i2c = board.I2C()
            sensor = adafruit_bme280.Adafruit_BME280_I2C(i2c, address=sensor_address)
            return sensor
        except Exception as e:
            print(f"Error setting up BME280 sensor: {e}")
            return None

    def read_inside_temp(self):
        if self.sensor:
            try:
                temperature_c = self.sensor.temperature + sensor_offset
                temperature_f = (temperature_c * 9/5) + 32
                return temperature_f
            except Exception as e:
                print(f"Error reading from BME280 sensor: {e}")
                return None
        else:
            return None
    def update_inside(self):
        temp = self.read_inside_temp()
        text = f"{temp:.1f}°F" if temp is not None else "--"
        self.inside_value.config(text=text, font=("Helvetica", 40, "bold"))
        self.app.after(sensor_refresh, self.update_inside)

    def start_weather_fetch(self):
        #daemon=True so this thread won't keep the program alive after the window closes
        threading.Thread(target=self.get_weather, daemon=True).start()


    def check_weather_queue(self):
        #Every half second, look in the mailbox. If a result arrived, show it.
        try:
            result = self.weather_queue.get_nowait()
        except queue.Empty:
            pass  #nothing yet, check again shortly
        else:
            if result[0] == "ok":
                _, data, hourly = result
                self.display_weather(data)
                if hourly is not None:  #the hourly request can fail on its own
                    self.display_hourly(hourly)
                self.last_update = datetime.now().strftime("%I:%M %p").lstrip("0")
                self.status.config(text=f"Weather updated {self.last_update}")
                #Success: schedule the next fetch
                self.app.after(weather_refresh, self.start_weather_fetch)
            else:
                print(f"Weather fetch failed: {result[1]}")
                #We don't touch the labels, so the last good data stays on screen
                if self.last_update:
                    self.status.config(text=f"Weather update failed - showing data from {self.last_update}")
                else:
                    self.status.config(text="Weather update failed - retrying soon")
                #Failure: try again sooner than the normal refresh
                self.app.after(retry_ms, self.start_weather_fetch)
        self.app.after(500, self.check_weather_queue)
    
    def get_weather(self):
        #Normal weather API
        api_key = ""
        #Add your own zip code here 
        zip_code = "00000"
        #Add your country here (Ex: "US")
        country_code = "US"
        url = f"https://api.openweathermap.org/data/2.5/weather?zip={zip_code},{country_code}&appid={api_key}"
        self.url = url
     
        response = requests.get(url)
        data = response.json()
        print(data)

        #If the code is 200 (Which means the API request went through) then start the code
        if data["cod"] == 200:
            self.display_weather(data)
            self.get_hourly_weather(data["coord"]["lat"], data["coord"]["lon"])

    def get_hourly_weather(self, latitude, longitude):
        #Hourly forecast API at the bottom of the screen
        params = {
            "latitude": latitude,
            "longitude": longitude,
            "hourly": "temperature_2m",
            "forecast_hours": 8,
            "temperature_unit": "fahrenheit",
            "timezone": "auto",
        }

        try:
            response = requests.get(self.url, params=params, timeout=10)
            response.raise_for_status()
            data = response.json()
        except requests.RequestException as error:
            print(f"Hourly forecast request failed: {error}")
            return

        hourly = []
        times = data["hourly"]["time"]
        temperatures = data["hourly"]["temperature_2m"]
        for index, (stamp, temperature) in enumerate(zip(times, temperatures)):
            label = "Now" if index == 0 else (
                datetime.fromisoformat(stamp).strftime("%I %p").lstrip("0"))
            hourly.append({"label": label, "temp_f": temperature})

        for (time_label, temperature_label), hour in zip(self.hour_labels, hourly):
            time_label.config(text=hour["label"])
            temperature = hour["temp_f"]
            temperature_label.config(
                text=f"{temperature:.0f}°" if temperature is not None else "--")
    
    def display_weather(self, data):

        #Current temp
        temperature = data["main"]["temp"]
        self.temperature_fahrenheit = (temperature - 273.15) * 9/5 + 32

        
        feels_like_data = data["main"]["feels_like"]

        #Weather conditions
        self.description = data["weather"][0]["description"]


        #Forcast data
        low = data["main"]["temp_min"]
        low_f = (low - 273.15) * 9/5 + 32
        high = data["main"]["temp_max"]
        high_f = (high - 273.15) * 9/5 + 32
        chance_of_rain = data.get("rain", {}).get("1h", 0)

        # Update display info
        self.outside_value.config(text=f"{self.temperature_fahrenheit:.1f}°F", font=("Helvetica", 40, "bold"), bg=self.background_color, fg="white")
        self.feels_like.config(text=f"Feels Like: \n{(feels_like_data - 273.15) * 9/5 + 32:.1f}°F", font=("Helvetica", 22, "bold"), bg=self.background_color, fg="white")
        self.description_label.config(text=self.description.capitalize(), font=("Helvetica", 22, "bold"), bg=self.background_color, fg="white")
        self.forecast_value.config(text=f"High: {high_f:.1f}°F\nLow: {low_f:.1f}°F\nRain: {chance_of_rain}%", font=("Helvetica", 22, "bold"), bg=self.background_color, fg="white")

    #Clock at the top
    def head_update(self, head):
        now = datetime.now()
        head.config(text=now.strftime("%A, %B %d, %Y %I:%M:%S %p"))
        self.app.after(1000, self.head_update, head)  # update every second

    
    
if __name__ == "__main__":
    root = tk.Tk()
    weather_app = Weather(root)
    root.mainloop()