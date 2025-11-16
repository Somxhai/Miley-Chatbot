# ใช้ Node.js official image
FROM node:20-alpine

# ตั้ง working directory
WORKDIR /app

# คัดลอก package.json และ package-lock.json
COPY package*.json ./

# ติดตั้ง dependencies
RUN npm install

# คัดลอกโค้ดทั้งหมด
COPY . .

# ตั้งค่า environment variable (optional, ใช้ dotenv แทน)
# ENV PORT=3000

# เปิด port
EXPOSE 3000

# สั่งรัน server
CMD ["node", "sendE5Qwen.js"]
