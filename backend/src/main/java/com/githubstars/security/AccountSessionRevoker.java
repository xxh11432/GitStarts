package com.githubstars.security;

import com.githubstars.service.AccountService.AccountDeleted;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.session.FindByIndexNameSessionRepository;
import org.springframework.stereotype.Component;
import org.springframework.transaction.event.TransactionalEventListener;

/** 数据库提交后再撤销各端会话，避免事务回滚时误登出。 */
@Component
public class AccountSessionRevoker {
    private static final Logger log = LoggerFactory.getLogger(AccountSessionRevoker.class);
    private final ObjectProvider<FindByIndexNameSessionRepository<?>> repositories;

    public AccountSessionRevoker(ObjectProvider<FindByIndexNameSessionRepository<?>> repositories) {
        this.repositories = repositories;
    }

    @TransactionalEventListener
    public void revoke(AccountDeleted event) {
        var sessions = repositories.getIfAvailable();
        if (sessions == null) {
            // 嵌入式容器没有 Spring Session 索引时，仍由请求入口校验用户。
            return;
        }
        try {
            var matches = sessions.findByPrincipalName(BusinessPrincipal.sessionName(event.userId()));
            for (String id : matches.keySet()) {
                try {
                    sessions.deleteById(id);
                } catch (RuntimeException failure) {
                    // 继续撤销其他设备，避免将含会话标识的异常详情写入日志。
                    log.warn("account_session_delete_failed type={}", failure.getClass().getSimpleName());
                }
            }
        } catch (RuntimeException failure) {
            log.warn("account_session_lookup_failed type={}", failure.getClass().getSimpleName());
        }
    }
}
