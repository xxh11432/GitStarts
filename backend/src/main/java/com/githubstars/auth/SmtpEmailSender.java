package com.githubstars.auth;

import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.mail.SimpleMailMessage;
import org.springframework.mail.javamail.JavaMailSender;
import org.springframework.stereotype.Component;

@Component
public final class SmtpEmailSender implements EmailSender {
    private final JavaMailSender sender;
    private final String from;
    private final boolean enabled;

    public SmtpEmailSender(ObjectProvider<JavaMailSender> sender,
                           @Value("${spring.mail.host:}") String host,
                           @Value("${spring.mail.username:}") String username,
                           @Value("${spring.mail.password:}") String password,
                           @Value("${app.email-from:}") String from) {
        this.sender = sender.getIfAvailable();
        this.from = from;
        enabled = !host.isBlank() && !username.isBlank() && !password.isBlank();
    }

    public boolean configured() { return enabled && sender != null && !from.isBlank(); }

    public Result send(String email, String code, int minutes) {
        if (!configured()) return Result.REJECTED;
        var mail = new SimpleMailMessage();
        mail.setFrom(from);
        mail.setTo(email);
        mail.setSubject("GitStars 邮箱验证码");
        mail.setText("你的 GitStars 验证码为 " + code + "，" + minutes
                + " 分钟内有效。请勿向任何人提供验证码。如非本人操作，请忽略此邮件。");
        sender.send(mail);
        return Result.ACCEPTED;
    }
}
